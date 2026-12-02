"""T00 / T06 — CLI: validate, providers, check --dry-run, and a full (mocked) run."""

from __future__ import annotations

import json

import pytest

from deprecation_watch.cli import main

from .conftest import FIX, ROOT, Recorder, happy_routes
from .test_notifiers import REPO, FakeGitHub

EXAMPLE = str(ROOT / "projects.example.yaml")


def factory(rec: Recorder):
    return rec.client


def test_validate_example_ok(capsys):
    assert main(["validate", "--config", EXAMPLE]) == 0
    out = capsys.readouterr().out
    assert out.startswith("OK") and "3 projects" in out and "[60, 30, 14, 7]" in out


@pytest.mark.parametrize("name,needle", [
    ("invalid-unknown-provider.yaml", "unknown provider"),
    ("invalid-duplicate-id.yaml", "duplicate id"),
    ("invalid-negative-window.yaml", "not a positive integer"),
    ("invalid-missing-name.yaml", "missing name"),
    ("invalid-yaml.yaml", "invalid YAML"),
    ("invalid-empty-project.yaml", "empty project"),
])
def test_validate_rejects_invalid(capsys, name, needle):
    assert main(["validate", "--config", str(FIX / "projects" / name)]) != 0
    assert needle in capsys.readouterr().out


def test_providers_lists_the_four_ids(capsys):
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    for pid in ("openai", "anthropic", "google", "xai"):
        assert f"\n{pid}  (" in "\n" + out
    assert "https://aistudio.google.com/docs/deprecations.md" in out
    assert "needs OPENAI_API_KEY" in out


def test_check_dry_run_prints_and_never_persists(tmp_path, capsys):
    state = tmp_path / "state" / "seen.json"
    rec = Recorder(happy_routes())
    env = dict(GITHUB_TOKEN="gh-test-token", GITHUB_REPOSITORY=REPO, WEBHOOK_URL="https://hooks.example.test/x")
    code = main(["check", "--config", EXAMPLE, "--state", str(state), "--dry-run", "--as-of", "2026-12-01"],
                env=env, client_factory=factory(rec))
    assert code == 10
    out = capsys.readouterr().out
    assert "# deprecation-watch report · 2026-12-01" in out
    assert "OpenAI model `gpt-4.1-mini` shuts down on 2027-01-14 (44 days)." in out
    assert not state.exists()
    # no GitHub / webhook call in dry-run: only official doc URLs were requested
    hosts = {r.url.host for r in rec.requests}
    assert "api.github.com" not in hosts and "hooks.example.test" not in hosts


def test_check_dry_run_json(tmp_path, capsys):
    rec = Recorder(happy_routes())
    main(["check", "--config", EXAMPLE, "--state", str(tmp_path / "s.json"), "--dry-run",
          "--as-of", "2026-12-01", "--format", "json"], env={}, client_factory=factory(rec))
    data = json.loads(capsys.readouterr().out)
    assert data["as_of"] == "2026-12-01" and data["exit_code"] == 10
    assert {e["item_id"] for e in data["events"]} == {"gpt-4.1-mini", "gpt-image-1", "gemini-3.1-flash-lite"}
    assert data["providers"]["xai"]["health"] == []


def test_check_write_state_flag_does_not_record_notifications(tmp_path):
    state = tmp_path / "seen.json"
    rec = Recorder(happy_routes())
    main(["check", "--config", EXAMPLE, "--state", str(state), "--dry-run", "--write-state",
          "--as-of", "2026-12-01"], env={}, client_factory=factory(rec))
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["notified"] == {} and "openai:gpt-4.1-mini" in data["items"]


def test_full_check_opens_issues_once_and_writes_state(tmp_path, capsys):
    gh = FakeGitHub()
    docs = Recorder(happy_routes())

    def route(request):
        if request.url.host == "api.github.com":
            return gh.handler(request)
        return docs.handler(request)

    import httpx

    client_factory = lambda: httpx.Client(transport=httpx.MockTransport(route))  # noqa: E731
    env = {"GITHUB_TOKEN": "gh-test-token", "GITHUB_REPOSITORY": REPO}
    state = tmp_path / "state" / "seen.json"
    args = ["check", "--config", EXAMPLE, "--state", str(state), "--as-of", "2026-12-01"]
    assert main(args, env=env, client_factory=client_factory) == 10
    assert len(gh.issues) == 3 and state.exists()
    data = json.loads(state.read_text(encoding="utf-8"))
    assert len(data["notified"]) == 3 and len(data["issues"]) == 3
    # same day again: nothing new, no new issue, exit 0
    assert main(args, env=env, client_factory=client_factory) == 0
    assert len(gh.issues) == 3


def test_check_exit_20_on_sick_source(tmp_path, capsys):
    routes = happy_routes()
    routes.pop("https://docs.grok.com/developers/release-notes.md")
    rec = Recorder(routes)
    code = main(["check", "--config", EXAMPLE, "--state", str(tmp_path / "s.json"), "--dry-run",
                 "--as-of", "2026-12-01"], env={}, client_factory=factory(rec))
    assert code == 20
    assert "source_health_warning" in capsys.readouterr().out


def test_check_invalid_config_and_bad_date(tmp_path, capsys):
    assert main(["check", "--config", str(FIX / "projects" / "invalid-duplicate-id.yaml"), "--dry-run"],
                env={}, client_factory=factory(Recorder({}))) == 2
    assert main(["check", "--config", EXAMPLE, "--dry-run", "--as-of", "01/12/2026"],
                env={}, client_factory=factory(Recorder({}))) == 2
