"""T04 — state/seen.json dedupe: same window twice = silent; tighter window = new; date change = changed."""

from __future__ import annotations

import json
import os
from datetime import date

from deprecation_watch import state as state_mod
from deprecation_watch.engine import EXIT_EVENTS, EXIT_OK, apply_to_state, run
from deprecation_watch.projects import load
from deprecation_watch.providers import openai
from deprecation_watch.providers.registry import all_adapters
from deprecation_watch.state import State, load_state, save_state

from .conftest import ROOT, fixture_text, happy_routes, make_ctx

EXAMPLE = ROOT / "projects.example.yaml"


def go(as_of: str, st: State, routes=None):
    ctx, _ = make_ctx(routes)
    return run(all_adapters(), ctx, load(EXAMPLE), st, date.fromisoformat(as_of))


def test_same_day_twice_does_not_duplicate(tmp_path):
    path = tmp_path / "state" / "seen.json"
    st = load_state(path)
    r1 = go("2026-12-01", st)
    assert r1.exit_code == EXIT_EVENTS and len(r1.alert_events) == 3
    save_state(path, apply_to_state(st, r1))

    st2 = load_state(path)
    r2 = go("2026-12-01", st2)
    assert r2.alert_events == []
    assert all(e.suppressed for e in r2.events)
    assert r2.exit_code == EXIT_OK
    # still the same windows two days later -> still silent
    assert go("2026-12-03", load_state(path)).alert_events == []
    # 2026-12-05: gpt-image-1 (2027-02-03) is now 60 days away -> exactly one new window alert
    later = go("2026-12-05", load_state(path)).alert_events
    assert [(e.item_id, e.window) for e in later] == [("gpt-image-1", 60)]


def test_tighter_window_triggers_update(tmp_path):
    path = tmp_path / "seen.json"
    st = State()
    save_state(path, apply_to_state(st, go("2026-12-01", st)))
    st = load_state(path)
    r30 = go("2026-12-20", st)
    mini = next(e for e in r30.alert_events if e.item_id == "gpt-4.1-mini")
    assert mini.code == "window_entered" and mini.window == 30
    save_state(path, apply_to_state(st, r30))
    st = load_state(path)
    r14 = go("2026-12-31", st)
    assert [e.window for e in r14.alert_events if e.item_id == "gpt-4.1-mini"] == [14]
    save_state(path, apply_to_state(st, r14))
    assert go("2027-01-02", load_state(path)).alert_events == []  # still 14-day window


def test_shutdown_date_change_is_detected(tmp_path):
    path = tmp_path / "seen.json"
    st = State()
    save_state(path, apply_to_state(st, go("2026-12-01", st)))

    routes = happy_routes()
    moved = fixture_text("openai", "deprecations.md").replace("Jan 14, 2027", "Mar 31, 2027")
    routes[openai.DEPRECATIONS_URL] = (200, moved, "text/markdown")
    st = load_state(path)
    r = go("2026-12-02", st, routes)
    changed = next(e for e in r.alert_events if e.item_id == "gpt-4.1-mini")
    assert changed.code == "shutdown_date_changed"
    assert changed.previous_shutdown_date == "2027-01-14" and changed.days_left == 119
    assert "changed from 2027-01-14 to 2027-03-31" in changed.message
    save_state(path, apply_to_state(st, r))
    # the next day nothing repeats (neither 'changed' nor a duplicate status alert)
    again = go("2026-12-03", load_state(path), routes)
    assert not [e for e in again.alert_events if e.item_id == "gpt-4.1-mini"]


def test_dedupe_key_shape_and_atomic_write(tmp_path, monkeypatch):
    st = State()
    r = go("2026-12-01", st)
    mini = next(e for e in r.events if e.item_id == "gpt-4.1-mini")
    assert mini.key == "openai|gpt-4.1-mini|2027-01-14|window-60"

    calls = []
    real = os.replace
    monkeypatch.setattr(state_mod.os, "replace", lambda a, b: (calls.append((a, b)), real(a, b))[1])
    path = tmp_path / "seen.json"
    save_state(path, apply_to_state(st, r))
    assert len(calls) == 1 and os.path.dirname(calls[0][0]) == str(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert "openai|gpt-4.1-mini|2027-01-14|window-60" in data["notified"]
    assert data["items"]["openai:gpt-4.1-mini"]["shutdown_date"] == "2027-01-14"
    assert not list(tmp_path.glob("*.tmp"))


def test_sick_source_keeps_last_good_state(tmp_path):
    st = State()
    st = apply_to_state(st, go("2026-12-01", st))
    before = dict(st.items)
    routes = happy_routes()
    routes[openai.DEPRECATIONS_URL] = (502, "bad gateway", "text/plain")
    r = go("2026-12-02", st, routes)
    st = apply_to_state(st, r)
    assert st.items["openai:gpt-4.1-mini"] == before["openai:gpt-4.1-mini"]
    assert not any(k.endswith("|missing") for k in st.notified)
