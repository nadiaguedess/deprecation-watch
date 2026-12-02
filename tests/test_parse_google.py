"""T01(c) / T02 — Gemini: 'No shutdown date announced', 'N/A' and automatic re-route."""

from __future__ import annotations

import json

from deprecation_watch.collect import FetchResult
from deprecation_watch.providers.google import CHANGELOG_URL, DEPRECATIONS_URL, MODELS_URL, GoogleAdapter
from deprecation_watch.textutil import parse_tables

from .conftest import fixture_text, make_ctx


def payloads(**extra: FetchResult) -> dict[str, FetchResult]:
    base = {
        "deprecations": FetchResult(DEPRECATIONS_URL, True, 200, fixture_text("google", "deprecations.md")),
        "changelog": FetchResult(CHANGELOG_URL, True, 200, fixture_text("google", "changelog.md")),
    }
    base.update(extra)
    return base


def markdoc_payloads(**extra: FetchResult) -> dict[str, FetchResult]:
    base = {
        "deprecations": FetchResult(DEPRECATIONS_URL, True, 200, fixture_text("google", "deprecations-markdoc.md")),
        "changelog": FetchResult(CHANGELOG_URL, True, 200, fixture_text("google", "changelog.md")),
    }
    base.update(extra)
    return base


def by_id(snap):
    return {f.id: f for f in snap.findings}


def test_dated_row_is_earliest_possible():
    f = by_id(GoogleAdapter().parse(payloads()))
    flash = f["gemini-2.5-flash"]
    assert flash.status == "deprecated" and flash.shutdown_date == "2026-06-17"
    assert flash.replacement == "gemini-3.1-flash"
    assert "earliest possible" in flash.notes


def test_no_shutdown_date_announced_and_na():
    f = by_id(GoogleAdapter().parse(payloads()))
    pro = f["gemini-2.5-pro"]
    assert pro.shutdown_date is None and "no shutdown date announced" in pro.notes
    latest = f["gemini-flash-lite-latest"]
    assert latest.shutdown_date is None and "N/A" in latest.notes and latest.replacement is None


def test_automatic_reroute_is_not_a_hard_shutdown():
    f = by_id(GoogleAdapter().parse(payloads()))
    lite = f["gemini-3.1-flash-lite"]
    assert lite.status == "rerouted"
    assert lite.shutdown_date == "2027-01-13"
    assert lite.replacement == "gemini-3.5-flash-lite"
    assert "slug may keep resolving" in lite.notes


def test_changelog_and_correct_host():
    snap = GoogleAdapter().parse(payloads())
    old = by_id(snap)["gemini-2.0-flash"]
    assert old.shutdown_date == "2027-02-25" and old.replacement == "gemini-3.1-flash"
    assert DEPRECATIONS_URL.startswith("https://aistudio.google.com/")
    ctx, rec = make_ctx()
    GoogleAdapter().collect(ctx)
    assert not any("ai.google.dev" in u for u in rec.urls())
    assert not any("generateContent" in u for u in rec.urls())


def test_models_api_presence_only():
    ctx, rec = make_ctx(env={"GEMINI_API_KEY": "placeholder-for-tests"})
    GoogleAdapter().collect(ctx)
    call = next(r for r in rec.requests if str(r.url).startswith(MODELS_URL))
    assert "x-goog-api-key" in call.headers and "key=" not in str(call.url)
    data = {"models": [{"name": "models/gemini-3.1-flash-lite"}, {"name": "models/gemini-3.5-flash-lite"}]}
    snap = GoogleAdapter().parse(payloads(models=FetchResult(MODELS_URL, True, 200, json.dumps(data))))
    assert snap.catalog_ids == {"gemini-3.1-flash-lite", "gemini-3.5-flash-lite"}


def test_zero_rows_is_health_warning_and_changelog_still_parsed():
    snap = GoogleAdapter().parse(payloads(deprecations=FetchResult(DEPRECATIONS_URL, True, 200, "# Moved\n")))
    assert any(h.source == "deprecations" for h in snap.health)
    assert "gemini-2.0-flash" in by_id(snap)  # changelog still parsed


def test_markdoc_tables_extract_model_date_and_replacement():
    """Official aistudio deprecations.md uses {% table %} (bullets + ---), not pipe tables."""
    snap = GoogleAdapter().parse(markdoc_payloads())
    assert not any(h.source == "deprecations" for h in snap.health)
    assert "deprecations" in snap.healthy_sources
    f = by_id(snap)

    neon = f["gemini-4-neon"]
    assert neon.shutdown_date is None and "no shutdown date announced" in neon.notes
    assert neon.replacement is None and neon.status == "deprecated"

    routed = f["gemini-3.7-flash"]
    assert routed.status == "rerouted"
    assert routed.shutdown_date is None and "N/A" in routed.notes
    assert routed.replacement == "gemini-3.8-flash"
    assert "slug may keep resolving" in routed.notes

    lite = f["gemini-3.1-flash-lite"]
    assert lite.status == "deprecated" and lite.shutdown_date == "2027-05-07"
    assert lite.replacement == "gemini-3.5-flash-lite"
    assert "earliest possible" in lite.notes

    tts = f["gemini-3.1-flash-tts-preview"]
    assert tts.shutdown_date == "2026-12-18"
    assert tts.replacement == "gemini-3.8-flash-tts"

    agent = f["deep-research-pro-preview-12-2025"]
    assert agent.kind == "feature"
    assert agent.shutdown_date == "2026-10-23"
    assert agent.replacement == "deep-research-preview-04-2026"


def test_markdoc_and_pipe_tables_can_coexist_in_one_document():
    pipe = fixture_text("google", "deprecations.md")
    markdoc = fixture_text("google", "deprecations-markdoc.md")
    tables = parse_tables(pipe + "\n\n" + markdoc)
    headings = [t.heading for t in tables]
    assert "Gemini 2.5 models" in headings
    assert "Gemini 4 models" in headings
    ids = [row[t.column("model", "agent", exclude=("replacement",))] for t in tables for row in t.rows]
    assert any("gemini-2.5-flash" in c for c in ids)
    assert any("gemini-4-neon" in c for c in ids)
