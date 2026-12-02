"""T02 / T03 — engine x projects.yaml: exact days, windows, one event per item, overdue, sick sources."""

from __future__ import annotations

import json
from datetime import date

from deprecation_watch.engine import EXIT_EVENTS, EXIT_HEALTH, render_event, run
from deprecation_watch.projects import load, parse
from deprecation_watch.providers import anthropic, openai
from deprecation_watch.providers.registry import all_adapters
from deprecation_watch.state import State

from .conftest import FIX, ROOT, happy_routes, make_ctx

EXAMPLE = ROOT / "projects.example.yaml"


def check(as_of: str, routes=None, env=None, cfg=None, state=None):
    ctx, _ = make_ctx(routes, env)
    return run(all_adapters(), ctx, cfg or load(EXAMPLE), state or State(), date.fromisoformat(as_of))


def ev(result, item_id):
    return next(e for e in result.events if e.item_id == item_id)


def test_exact_days_window_and_projects_listed_once():
    r = check("2026-12-01")
    assert r.health_events == []
    mini = ev(r, "gpt-4.1-mini")
    assert mini.code == "window_entered" and mini.days_left == 44 and mini.window == 60
    assert [p.project_id for p in mini.projects] == ["billing-api", "docs-assistant"]
    assert all(p.days_left == 44 for p in mini.projects)
    assert sum(1 for e in r.events if e.item_id == "gpt-4.1-mini") == 1  # one event, two projects
    assert "support-bot" not in mini.message
    assert mini.severity == "info"
    assert r.exit_code == EXIT_EVENTS


def test_alert_text_matches_contract():
    msg = ev(check("2026-12-01"), "gpt-4.1-mini").message
    assert msg == (
        "deprecation-watch · window_entered\n\n"
        "OpenAI model `gpt-4.1-mini` shuts down on 2027-01-14 (44 days).\n"
        "Recommended replacement: `gpt-6-luna`.\n"
        "Source: https://developers.openai.com/api/docs/deprecations.md\n\n"
        "Projects at risk:\n"
        "- Billing API (`billing-api`) — breaks in 44 days\n"
        "- Docs assistant (`docs-assistant`) — breaks in 44 days\n"
    )


def test_outside_windows_is_new_deprecation_and_unwatched_items_ignored():
    r = check("2026-12-01")
    img = ev(r, "gpt-image-1")
    assert img.code == "new_deprecation" and img.days_left == 64 and img.window is None
    assert [p.project_id for p in img.projects] == ["billing-api"]
    ids = {e.item_id for e in r.events}
    assert "o4-mini" not in ids and "claude-opus-4-20250514" not in ids  # nobody uses them
    # Anthropic "Not sooner than" on watched models never opens a window
    assert "claude-sonnet-4-6" not in ids and "claude-haiku-4-5-20251001" not in ids


def test_rerouted_alert_does_not_claim_immediate_break():
    lite = ev(check("2026-12-01"), "gemini-3.1-flash-lite")
    assert lite.code == "window_entered" and lite.days_left == 43
    assert "re-routed on 2027-01-13" in lite.message
    assert "slug may keep resolving" in lite.message
    assert "behavior changes in 43 days" in lite.message
    assert {p.project_id for p in lite.projects} == {"billing-api", "docs-assistant"}


def test_windows_tighten_with_as_of():
    assert ev(check("2026-12-20"), "gpt-4.1-mini").window == 30
    w14 = ev(check("2026-12-31"), "gpt-4.1-mini")
    assert w14.days_left == 14 and w14.window == 14 and w14.severity == "warning"
    w7 = ev(check("2027-01-07"), "gpt-4.1-mini")
    assert w7.window == 7 and w7.severity == "critical"


def test_overdue_item_is_explicit():
    r = check("2027-01-20")
    mini = ev(r, "gpt-4.1-mini")
    assert mini.code == "overdue" and mini.days_left == -6 and mini.severity == "critical"
    assert "was scheduled to shut down on 2027-01-14 (6 days ago)" in mini.message
    assert "past the shutdown date" in mini.message
    assert {p.project_id for p in mini.projects} == {"billing-api", "docs-assistant"}


def test_endpoint_matching_with_and_without_v1(tmp_path):
    cfg = parse({"projects": [{"id": "agent", "name": "Agent", "providers": {
        "openai": {"endpoints": ["/assistants", "POST /v1/threads/runs"]}}}]})
    r = check("2026-12-01", cfg=cfg)
    ids = {e.item_id for e in r.events}
    assert "/v1/assistants" in ids and "/v1/threads/runs" in ids
    assert ev(r, "/v1/assistants").code == "overdue"


def test_alias_matching_and_windows_days_alias():
    cfg = load(FIX / "projects" / "valid-with-alias.yaml")
    assert cfg.window_days == [30, 7]
    cfg2 = parse({"projects": [{"name": "Snap", "providers": {"openai": {"models": ["gpt-4.1-mini-2025-04-14"]}}}]})
    e = ev(check("2026-12-01", cfg=cfg2), "gpt-4.1-mini")
    assert [p.project_id for p in e.projects] == ["snap"]  # id derived from the name


def test_sick_provider_does_not_stop_others_nor_mark_missing():
    routes = happy_routes()
    routes[anthropic.DEPRECATIONS_URL] = (500, "boom", "text/plain")
    models = {"data": [{"id": "gpt-6-luna", "shutdown_date": None}]}
    routes[openai.MODELS_URL] = (500, "boom", "text/plain")
    r = check("2026-12-01", routes=routes, env={"OPENAI_API_KEY": "placeholder-for-tests"})
    assert r.exit_code == EXIT_HEALTH
    sources = {(e.provider, e.item_id) for e in r.health_events}
    assert ("anthropic", "model_deprecations") in sources and ("openai", "models") in sources
    assert ev(r, "gpt-4.1-mini").code == "window_entered"  # other sources still alert
    assert not any(e.code == "watched_item_missing" for e in r.events)  # never from a sick catalog
    assert "last good state is kept" in r.health_events[0].message

    # with a healthy catalog, an id nobody lists anymore IS reported
    routes[openai.MODELS_URL] = (200, json.dumps(models), "application/json")
    cfg = parse({"projects": [{"id": "legacy-job", "name": "Legacy job",
                               "providers": {"openai": {"models": ["gpt-ghost-1", "gpt-6-luna"]}}}]})
    r2 = check("2026-12-01", routes=routes, env={"OPENAI_API_KEY": "placeholder-for-tests"}, cfg=cfg)
    missing = [e for e in r2.events if e.code == "watched_item_missing"]
    assert [e.item_id for e in missing] == ["gpt-ghost-1"]
    assert missing[0].severity == "critical"


def test_adapter_crash_is_isolated():
    class Boom:
        name = "openai"
        display_name = "OpenAI"
        sources = ()

        def collect(self, ctx):
            raise RuntimeError("kaboom")

        def parse(self, payloads):  # pragma: no cover
            return None

    ctx, _ = make_ctx()
    adapters = [Boom()] + [a for a in all_adapters() if a.name != "openai"]
    r = run(adapters, ctx, load(EXAMPLE), State(), date(2026, 12, 1))
    assert any("adapter crashed" in e.health.reason for e in r.health_events)
    assert ev(r, "gemini-3.1-flash-lite")  # google still evaluated


def test_render_event_for_no_date():
    cfg = parse({"projects": [{"id": "x", "name": "X", "providers": {"anthropic": {"models": ["claude-opus-4-20250514"]}}}]})
    e = ev(check("2026-12-01", cfg=cfg), "claude-opus-4-20250514")
    assert e.code == "new_deprecation" and e.days_left is None
    assert "no shutdown date announced yet" in render_event(e)
    assert "affected (no date yet)" in e.message
