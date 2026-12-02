"""T01(a) / T02 — OpenAI: Markdown tables + OpenAPI deprecated operations; broken layouts."""

from __future__ import annotations

import json

from deprecation_watch.collect import FetchResult
from deprecation_watch.providers.openai import (
    CHANGELOG_URL,
    DEPRECATIONS_URL,
    MODELS_URL,
    OPENAPI_URL,
    OpenAIAdapter,
)

from .conftest import fixture_text, make_ctx


def ok(url: str, text: str) -> FetchResult:
    return FetchResult(url, True, 200, text, "text/markdown")


def payloads(**overrides: FetchResult) -> dict[str, FetchResult]:
    base = {
        "deprecations": ok(DEPRECATIONS_URL, fixture_text("openai", "deprecations.md")),
        "openapi": ok(OPENAPI_URL, fixture_text("openai", "openapi-snippet.json")),
        "changelog": ok(CHANGELOG_URL, fixture_text("openai", "changelog.md")),
    }
    base.update(overrides)
    return base


def by_id(snap):
    return {f.id: f for f in snap.findings}


def test_markdown_tables_models_endpoints_and_past():
    snap = OpenAIAdapter().parse(payloads())
    assert snap.healthy
    f = by_id(snap)
    mini = f["gpt-4.1-mini"]
    assert mini.kind == "model" and mini.status == "deprecated"
    assert mini.shutdown_date == "2027-01-14"  # "Jan 14, 2027"
    assert mini.replacement == "gpt-6-luna"
    assert mini.aliases == ["gpt-4.1-mini-2025-04-14"]  # every backticked id becomes an alias
    assert mini.source_url == DEPRECATIONS_URL
    assert f["gpt-image-1"].shutdown_date == "2027-02-03"
    assert f["o4-mini"].aliases == ["o4-mini-2025-04-16"]
    assistants = f["/v1/assistants"]
    assert assistants.kind == "endpoint" and assistants.shutdown_date == "2026-08-26"
    assert assistants.replacement == "/v1/responses"
    assert f["/v1/realtime"].shutdown_date == "2027-06-02"  # "June 2, 2027"
    past = f["gpt-4.5-preview"]
    assert past.status == "shutdown" and past.shutdown_date == "2025-07-14"


def test_openapi_deprecated_operations():
    snap = OpenAIAdapter().parse(payloads())
    f = by_id(snap)
    runs = f["/v1/threads/runs"]
    assert runs.kind == "endpoint" and runs.status == "deprecated" and runs.source == "openapi"
    assert runs.shutdown_date == "2026-08-26"  # date found in the operation description
    assert "POST /v1/threads/runs" in runs.aliases
    msgs = f["/v1/threads/{thread_id}/messages"]
    assert "GET /v1/threads/{thread_id}/messages" in msgs.aliases
    assert "POST /v1/threads/{thread_id}/messages" in msgs.aliases
    # not deprecated in the spec -> not a finding; a route that vanished is not invented
    assert "/v1/responses" not in f and "/v1/chat/completions" not in f
    assert not any(x.source == "openapi" and x.id == "/v1/assistants" for x in snap.findings)


def test_changelog_complementary_finding():
    f = by_id(OpenAIAdapter().parse(payloads()))
    audio = f["gpt-4o-audio-preview"]
    assert audio.shutdown_date == "2027-04-07" and audio.replacement == "gpt-realtime"
    assert audio.notice_date == "2026-11-20"
    assert "gpt-6-luna" not in f  # a release line is not a deprecation


def test_models_api_shutdown_date_and_catalog():
    models = {"object": "list", "data": [
        {"id": "gpt-4.1-mini", "object": "model", "shutdown_date": "2027-01-14"},
        {"id": "gpt-6-luna", "object": "model", "shutdown_date": None},
        {"id": "o3-legacy", "object": "model", "shutdown_date": "2026-09-01"},
    ]}
    snap = OpenAIAdapter().parse(payloads(models=ok(MODELS_URL, json.dumps(models))))
    assert snap.catalog_ids == {"gpt-4.1-mini", "gpt-6-luna", "o3-legacy"}
    legacy = by_id(snap)["o3-legacy"]
    assert legacy.shutdown_date == "2026-09-01" and legacy.source == "models"


def test_models_api_only_called_with_key():
    ctx, rec = make_ctx(env={})
    OpenAIAdapter().collect(ctx)
    assert MODELS_URL not in rec.urls()
    ctx2, rec2 = make_ctx(env={"OPENAI_API_KEY": "placeholder-for-tests"})
    OpenAIAdapter().collect(ctx2)
    calls = [r for r in rec2.requests if str(r.url) == MODELS_URL]
    assert len(calls) == 1 and calls[0].headers["authorization"].startswith("Bearer ")


def test_broken_layout_and_errors_become_health_warnings():
    a = OpenAIAdapter()
    broken = a.parse(payloads(deprecations=ok(DEPRECATIONS_URL, "# Deprecations\n\nWe moved things around.\n")))
    assert any(h.source == "deprecations" and "no deprecation table rows" in h.reason for h in broken.health)
    assert "deprecations" not in broken.healthy_sources
    assert by_id(broken)["/v1/threads/runs"]  # the other source still parsed

    bad_json = a.parse(payloads(openapi=ok(OPENAPI_URL, "<html>oops</html>")))
    assert any(h.source == "openapi" for h in bad_json.health)

    down = a.parse(payloads(deprecations=FetchResult(DEPRECATIONS_URL, False, 503, error="HTTP 503")))
    assert any(h.source == "deprecations" and "503" in h.reason for h in down.health)

    empty = a.parse({})
    assert {h.source for h in empty.health} == {"deprecations", "openapi"}
    assert empty.findings == []


def test_collect_survives_timeout():
    ctx, _ = make_ctx(routes={OPENAPI_URL: (-1, "", "")})
    payloads_ = OpenAIAdapter().collect(ctx)
    assert not payloads_["openapi"].ok and "Timeout" in payloads_["openapi"].error
    assert not payloads_["deprecations"].ok  # 404 from the mock router
