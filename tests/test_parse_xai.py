"""T01(d) / T02 — xAI: release notes + llms.txt -> migration guides with date and redirect."""

from __future__ import annotations

from deprecation_watch.providers.xai import (
    LLMS_TXT_URL,
    RELEASE_NOTES_URL,
    XAIAdapter,
    migration_urls,
)

from .conftest import fixture_text, happy_routes, make_ctx


def by_id(snap):
    return {f.id: f for f in snap.findings}


def snapshot(routes=None, env=None):
    ctx, rec = make_ctx(routes, env)
    adapter = XAIAdapter()
    return adapter.parse(adapter.collect(ctx)), rec


def test_llms_txt_discovers_migration_guides():
    urls = migration_urls(fixture_text("xai", "llms.txt"))
    assert urls == [
        "https://docs.grok.com/developers/migration/may-15-retirement.md",
        "https://docs.grok.com/developers/migration/imagine-image-quality-nov-2.md",
    ]
    assert migration_urls("see https://evil.example/developers/migration/x.md") == [
        "https://docs.grok.com/developers/migration/x.md"
    ]  # always resolved against the official docs host


def test_release_notes_conservative_parse():
    snap, rec = snapshot()
    assert snap.healthy, snap.health
    f = by_id(snap)
    mini = f["grok-3-mini"]
    assert mini.status == "deprecated" and mini.shutdown_date == "2027-02-15"
    assert mini.replacement == "grok-4.7-mini" and mini.source_url == RELEASE_NOTES_URL
    assert f["grok-2-vision-1212"].shutdown_date == "2026-05-15"
    assert "grok-4.7" not in f  # a release announcement is not a deprecation
    # never calls the non-existent deprecations page
    assert not any("/developers/deprecations" in u for u in rec.urls())


def test_migration_guide_redirect_is_rerouted_with_date():
    snap, _ = snapshot()
    f = by_id(snap)
    g3 = f["grok-3"]
    assert g3.status == "rerouted" and g3.shutdown_date == "2026-05-15" and g3.replacement == "grok-4.7"
    assert "May 15 retirement" in g3.notes
    assert f["grok-3-fast"].status == "rerouted"
    img = f["grok-imagine-image"]
    assert img.status == "rerouted" and img.shutdown_date == "2027-01-20"
    assert img.replacement == "grok-imagine-image-2"


def test_release_notes_layout_break_is_health_warning():
    routes = happy_routes()
    routes[RELEASE_NOTES_URL] = (200, "Release notes moved. Nothing here.\n", "text/markdown")
    snap, _ = snapshot(routes)
    assert any(h.source == "release_notes" and "no dated release-note section" in h.reason for h in snap.health)
    assert "grok-3" in by_id(snap)  # guides discovered through llms.txt still parsed


def test_missing_index_and_guides_are_health_warnings():
    routes = happy_routes()
    del routes[LLMS_TXT_URL]
    snap, _ = snapshot(routes)
    assert any(h.source == "llms_index" for h in snap.health)
    routes2 = happy_routes()
    del routes2["https://docs.grok.com/developers/migration/may-15-retirement.md"]
    snap2, _ = snapshot(routes2)
    assert any(h.source == "migration" and "404" in h.reason for h in snap2.health)
