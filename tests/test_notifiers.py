"""T05 — notifiers with mocked HTTP only: GitHub Issue create/update, webhook, Discord, Slack, Telegram."""

from __future__ import annotations

import json
import re
from datetime import date

import httpx

from deprecation_watch.engine import apply_to_state, run
from deprecation_watch.notifiers.github_issue import GitHubIssueNotifier, marker
from deprecation_watch.notifiers.webhook import WebhookNotifier, detect_preset
from deprecation_watch.projects import load
from deprecation_watch.providers import anthropic
from deprecation_watch.providers.registry import all_adapters
from deprecation_watch.state import State

from .conftest import ROOT, happy_routes, make_ctx

EXAMPLE = ROOT / "projects.example.yaml"
REPO = "acme/watch"


class FakeGitHub:
    def __init__(self) -> None:
        self.issues: dict[int, dict] = {}
        self.comments: dict[int, list[str]] = {}
        self.calls: list[tuple[str, str]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        assert request.headers["authorization"] == "Bearer gh-test-token"
        base = f"/repos/{REPO}/issues"
        if request.method == "GET" and path == base:
            state = request.url.params.get("state", "open")
            label = request.url.params.get("labels")
            out = [i for i in self.issues.values()
                   if (state == "all" or i["state"] == state) and (not label or label in i["labels"])]
            return httpx.Response(200, json=out)
        if request.method == "POST" and path == base:
            body = json.loads(request.content)
            n = len(self.issues) + 1
            self.issues[n] = {"number": n, "state": "open", **body}
            return httpx.Response(201, json=self.issues[n])
        m = re.fullmatch(rf"{base}/(\d+)", path)
        if request.method == "PATCH" and m:
            n = int(m.group(1))
            self.issues[n].update(json.loads(request.content))
            return httpx.Response(200, json=self.issues[n])
        m = re.fullmatch(rf"{base}/(\d+)/comments", path)
        if request.method == "POST" and m:
            self.comments.setdefault(int(m.group(1)), []).append(json.loads(request.content)["body"])
            return httpx.Response(201, json={"id": 1})
        return httpx.Response(404)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def result_for(as_of: str, st: State | None = None, routes=None):
    ctx, _ = make_ctx(routes)
    return run(all_adapters(), ctx, load(EXAMPLE), st or State(), date.fromisoformat(as_of))


def test_github_issue_created_with_table_days_replacement_link_and_key():
    gh = FakeGitHub()
    n = GitHubIssueNotifier("gh-test-token", REPO, gh.client())
    numbers = n.notify(result_for("2026-12-01"))
    assert len(gh.issues) == 3 and len(numbers) == 3
    issue = next(i for i in gh.issues.values() if "gpt-4.1-mini" in i["title"])
    body = issue["body"]
    assert marker("openai:gpt-4.1-mini") in body
    assert "deprecation-watch-event: openai|gpt-4.1-mini|2027-01-14|window-60" in body
    assert "| Project | Owner | Days left | Replacement | Official source |" in body
    assert "| Billing API (`billing-api`) | platform-team | 44 | `gpt-6-luna` |" in body
    assert "| Docs assistant (`docs-assistant`) | — | 44 |" in body
    assert "https://developers.openai.com/api/docs/deprecations.md" in body
    assert "shuts down in 44 days" in issue["title"]
    assert set(issue["labels"]) == {"deprecation-watch", "provider:openai", "severity:info",
                                    "project:billing-api", "project:docs-assistant"}


def test_second_call_same_item_updates_instead_of_opening_new_issue():
    gh = FakeGitHub()
    n = GitHubIssueNotifier("gh-test-token", REPO, gh.client())
    st = State()
    r1 = result_for("2026-12-01", st)
    n.notify(r1)
    apply_to_state(st, r1)
    posts_before = sum(1 for m, p in gh.calls if m == "POST" and p.endswith("/issues"))

    r2 = result_for("2026-12-20", st)  # 30-day window: new event key, same item
    n.notify(r2)
    posts_after = sum(1 for m, p in gh.calls if m == "POST" and p.endswith("/issues"))
    assert posts_after == posts_before  # no new issue
    issue = next(i for i in gh.issues.values() if "gpt-4.1-mini" in i["title"])
    assert "window-30" in issue["body"] and "severity:warning" in issue["labels"]
    assert any("window-30" in c for c in gh.comments[issue["number"]])
    assert len(gh.issues) == 3


def test_source_health_rolling_issue_reopens_when_closed():
    gh = FakeGitHub()
    n = GitHubIssueNotifier("gh-test-token", REPO, gh.client())
    routes = happy_routes()
    routes[anthropic.DEPRECATIONS_URL] = (503, "down", "text/plain")
    sick = result_for("2026-12-01", routes=routes)
    num = n.notify_health(sick.health_events)
    assert gh.issues[num]["labels"] == ["deprecation-watch", "source-health"]
    assert "model_deprecations" in gh.issues[num]["body"]
    gh.issues[num]["state"] = "closed"
    again = n.notify_health(sick.health_events)
    assert again == num and gh.issues[num]["state"] == "open"
    assert len([i for i in gh.issues.values() if "source-health" in i["labels"]]) == 1


def test_github_from_env_requires_token_and_repo():
    assert GitHubIssueNotifier.from_env({}) is None
    assert GitHubIssueNotifier.from_env({"GITHUB_REPOSITORY": REPO}) is None


class Sink:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(204)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def test_webhook_generic_payload():
    sink = Sink()
    wh = WebhookNotifier.from_env({"WEBHOOK_URL": "https://hooks.example.test/deprecations"}, sink.client())
    assert wh.preset == "generic"
    r = result_for("2026-12-01")
    assert wh.notify(r) == 3
    body = json.loads(sink.requests[0].content)
    mini = next(json.loads(q.content) for q in sink.requests if json.loads(q.content)["item"] == "gpt-4.1-mini")
    assert set(body) >= {"event_code", "provider", "item", "shutdown_date", "days_left", "replacement",
                         "source_url", "projects", "severity", "key"}
    assert mini["days_left"] == 44 and mini["replacement"] == "gpt-6-luna"
    assert [p["project_id"] for p in mini["projects"]] == ["billing-api", "docs-assistant"]


def test_discord_slack_and_alias():
    r = result_for("2026-12-01")
    assert detect_preset("https://discord.com/api/webhooks/1/abc") == "discord"
    assert detect_preset("https://hooks.slack.com/services/T/B/X") == "slack"
    assert detect_preset("https://n8n.example.test/webhook/x", "n8n") == "n8n"

    d = Sink()
    WebhookNotifier.from_env({"WEBHOOK_URL": "https://discord.com/api/webhooks/1/abc"}, d.client()).notify(r)
    assert set(json.loads(d.requests[0].content)) == {"content"}
    assert "deprecation-watch ·" in json.loads(d.requests[0].content)["content"]

    s = Sink()
    WebhookNotifier.from_env({"ALERT_WEBHOOK_URL": "https://hooks.slack.com/services/T/B/X"}, s.client()).notify(r)
    assert set(json.loads(s.requests[0].content)) == {"text"}


def test_telegram_send_message():
    sink = Sink()
    wh = WebhookNotifier.from_env({"TELEGRAM_BOT_TOKEN": "tg-test", "TELEGRAM_CHAT_ID": "-100"}, sink.client())
    wh.notify(result_for("2026-12-01"))
    req = sink.requests[0]
    assert str(req.url) == "https://api.telegram.org/bottg-test/sendMessage"
    body = json.loads(req.content)
    assert body["chat_id"] == "-100" and body["text"].startswith("deprecation-watch ·")


def test_webhook_does_nothing_without_configuration():
    assert WebhookNotifier.from_env({}) is None
    assert WebhookNotifier.from_env({"TELEGRAM_BOT_TOKEN": "only-token"}) is None
