"""T01(b) / T02 — Anthropic: 'Not sooner than' is not a date, 'To be announced' is null."""

from __future__ import annotations

import json

from deprecation_watch.collect import FetchResult
from deprecation_watch.providers.anthropic import (
    ANTHROPIC_VERSION,
    DEPRECATIONS_URL,
    MODELS_URL,
    AnthropicAdapter,
)

from .conftest import fixture_text, make_ctx


def md(text: str) -> dict[str, FetchResult]:
    return {"model_deprecations": FetchResult(DEPRECATIONS_URL, True, 200, text, "text/markdown")}


def by_id(snap):
    return {f.id: f for f in snap.findings}


def test_status_table_dates_and_replacements():
    snap = AnthropicAdapter().parse(md(fixture_text("anthropic", "model-deprecations.md")))
    assert snap.healthy
    f = by_id(snap)
    s45 = f["claude-sonnet-4-5-20250929"]
    assert s45.status == "deprecated" and s45.shutdown_date == "2027-03-03"
    assert s45.notice_date == "2026-11-03" and s45.replacement == "claude-sonnet-4-6"
    retired = f["claude-3-haiku-20240307"]
    assert retired.status == "shutdown" and retired.shutdown_date == "2026-01-05"


def test_not_sooner_than_is_not_a_shutdown_date():
    f = by_id(AnthropicAdapter().parse(md(fixture_text("anthropic", "model-deprecations.md"))))
    haiku = f["claude-haiku-4-5-20251001"]
    assert haiku.status == "active"
    assert haiku.shutdown_date is None
    assert "not sooner than 2026-10-15" in haiku.notes
    assert f["claude-sonnet-4-6"].shutdown_date is None


def test_to_be_announced_and_na_are_null():
    f = by_id(AnthropicAdapter().parse(md(fixture_text("anthropic", "model-deprecations.md"))))
    opus = f["claude-opus-4-20250514"]
    assert opus.status == "deprecated" and opus.shutdown_date is None
    assert opus.replacement == "claude-opus-4-5"
    legacy = f["claude-3-5-haiku-20241022"]
    assert legacy.shutdown_date is None and "legacy" in legacy.notes


def test_parameter_deprecations_table():
    f = by_id(AnthropicAdapter().parse(md(fixture_text("anthropic", "model-deprecations.md"))))
    old = f["max_tokens_to_sample"]
    assert old.kind == "parameter" and old.status == "shutdown" and old.shutdown_date == "2025-02-01"
    assert old.replacement == "max_tokens"
    budget = f["thinking.budget_tokens"]
    assert budget.kind == "parameter" and budget.status == "deprecated" and budget.shutdown_date is None


def test_models_api_lifecycle_and_headers():
    ctx, rec = make_ctx(env={"ANTHROPIC_API_KEY": "placeholder-for-tests"})
    AnthropicAdapter().collect(ctx)
    call = next(r for r in rec.requests if str(r.url) == MODELS_URL)
    assert call.headers["anthropic-version"] == ANTHROPIC_VERSION
    assert "x-api-key" in call.headers

    data = {"data": [
        {"id": "claude-sonnet-4-6", "lifecycle": "active", "deprecated_at": None, "retires_at": None},
        {"id": "claude-opus-4-20250514", "lifecycle": "deprecated", "deprecated_at": "2026-10-28T00:00:00Z",
         "retires_at": "2026-11-15T00:00:00Z"},
    ]}
    payload = md(fixture_text("anthropic", "model-deprecations.md"))
    payload["models"] = FetchResult(MODELS_URL, True, 200, json.dumps(data), "application/json")
    snap = AnthropicAdapter().parse(payload)
    assert snap.catalog_ids == {"claude-sonnet-4-6", "claude-opus-4-20250514"}
    opus = by_id(snap)["claude-opus-4-20250514"]
    # a past retires_at on a deprecated model = delayed retirement; the status stays deprecated
    assert opus.status == "deprecated" and opus.shutdown_date == "2026-11-15"


def test_canonical_url_only():
    ctx, rec = make_ctx()
    AnthropicAdapter().collect(ctx)
    assert rec.urls() == [DEPRECATIONS_URL]
    assert "platform.claude.com" in DEPRECATIONS_URL


def test_broken_layout_is_health_warning():
    snap = AnthropicAdapter().parse(md("# Model deprecations\n\nNew layout without tables.\n"))
    assert len(snap.health) == 1 and "no model status rows" in snap.health[0].reason
    assert snap.findings == []
    gone = AnthropicAdapter().parse({"model_deprecations": FetchResult(DEPRECATIONS_URL, False, 404, error="HTTP 404")})
    assert gone.health and gone.findings == []
