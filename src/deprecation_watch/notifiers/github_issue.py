"""GitHub Issues notifier (default inside GitHub Actions).

- Auth: the built-in ``GITHUB_TOKEN`` (no extra secret) + ``GITHUB_REPOSITORY`` (owner/repo).
- One issue per watched item. The body carries a hidden marker
  ``<!-- deprecation-watch-key: provider:item -->``. If an OPEN issue with that marker exists,
  it is updated (body + labels) and a comment records the new window/days; no duplicate issue.
- Labels: ``deprecation-watch``, ``provider:<id>``, ``severity:<info|warning|critical>``,
  ``project:<id>`` for every project at risk.
  Severity rule: overdue / <=7 days / missing item = critical; <=30 days = warning;
  60-day window, new deprecation without date = info.
- Source health: one rolling ``source-health`` issue, reopened if it was closed.
"""

from __future__ import annotations

from collections.abc import Mapping

import httpx

from ..engine import DISPLAY, RunResult
from ..models import Event

API = "https://api.github.com"
MARKER = "deprecation-watch-key"
HEALTH_LABEL = "source-health"


def marker(item_key: str) -> str:
    return f"<!-- {MARKER}: {item_key} -->"


def labels_for(e: Event) -> list[str]:
    labels = ["deprecation-watch", f"provider:{e.provider}", f"severity:{e.severity}"]
    labels += [f"project:{p.project_id}" for p in e.projects]
    return labels


def issue_title(e: Event) -> str:
    disp = DISPLAY.get(e.provider, e.provider)
    if e.code == "watched_item_missing":
        return f"[deprecation-watch] {disp} `{e.item_id}` missing from the models catalog"
    if e.days_left is None:
        return f"[deprecation-watch] {disp} `{e.item_id}` deprecated (no date yet)"
    if e.days_left <= 0:
        return f"[deprecation-watch] {disp} `{e.item_id}` past shutdown date"
    return f"[deprecation-watch] {disp} `{e.item_id}` shuts down in {e.days_left} days"


def issue_body(e: Event) -> str:
    f = e.finding
    rows = ["| Project | Owner | Days left | Replacement | Official source |", "|---|---|---|---|---|"]
    repl = f"`{f.replacement}`" if f and f.replacement else "—"
    src = f.source_url if f else "—"
    for p in e.projects:
        days = "—" if p.days_left is None else str(p.days_left)
        rows.append(f"| {p.name} (`{p.project_id}`) | {p.owner or '—'} | {days} | {repl} | {src} |")
    return (
        f"{marker(e.item_key)}\n<!-- deprecation-watch-event: {e.key} -->\n\n"
        f"```\n{e.message.rstrip()}\n```\n\n" + "\n".join(rows) + "\n\n"
        "_Opened by deprecation-watch (deterministic, no LLM)._\n"
    )


def health_body(events: list[Event]) -> str:
    lines = [marker("source-health"), "", "Sources that failed in the last run:", ""]
    for e in events:
        h = e.health
        if h:
            lines.append(f"- **{DISPLAY.get(h.provider, h.provider)}** `{h.source}` — {h.reason} ({h.source_url or 'n/a'})")
    lines += ["", "The last good state of these sources was kept. Nothing from them was treated as removed."]
    return "\n".join(lines) + "\n"


class GitHubIssueNotifier:
    def __init__(self, token: str, repository: str, client: httpx.Client | None = None, api: str = API) -> None:
        self.repo = repository
        self.api = api.rstrip("/")
        self.client = client or httpx.Client(timeout=20.0)
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    @classmethod
    def from_env(cls, env: Mapping[str, str], client: httpx.Client | None = None) -> GitHubIssueNotifier | None:
        token, repo = env.get("GITHUB_TOKEN"), env.get("GITHUB_REPOSITORY")
        if not token or not repo:
            return None
        return cls(token, repo, client, env.get("GITHUB_API_URL") or API)

    def _url(self, path: str) -> str:
        return f"{self.api}/repos/{self.repo}{path}"

    def _find(self, item_key: str, label: str, state: str = "open") -> dict | None:
        resp = self.client.get(
            self._url("/issues"), headers=self.headers,
            params={"state": state, "labels": label, "per_page": 100},
        )
        resp.raise_for_status()
        for issue in resp.json():
            if "pull_request" in issue:
                continue
            if marker(item_key) in (issue.get("body") or ""):
                return issue
        return None

    def notify_event(self, e: Event) -> int:
        """Create or update the issue of this item. Returns the issue number."""
        existing = self._find(e.item_key, "deprecation-watch")
        payload = {"title": issue_title(e), "body": issue_body(e), "labels": labels_for(e)}
        if existing:
            number = int(existing["number"])
            self.client.patch(self._url(f"/issues/{number}"), headers=self.headers, json=payload).raise_for_status()
            comment = f"Update · `{e.code}` · {e.days_left if e.days_left is not None else 'no'} days left · key `{e.key}`"
            self.client.post(
                self._url(f"/issues/{number}/comments"), headers=self.headers, json={"body": comment}
            ).raise_for_status()
            return number
        resp = self.client.post(self._url("/issues"), headers=self.headers, json=payload)
        resp.raise_for_status()
        return int(resp.json()["number"])

    def notify_health(self, events: list[Event]) -> int | None:
        if not events:
            return None
        body = health_body(events)
        payload = {"title": "[deprecation-watch] source health", "body": body,
                   "labels": ["deprecation-watch", HEALTH_LABEL]}
        existing = self._find("source-health", HEALTH_LABEL, state="all")
        if existing:
            number = int(existing["number"])
            patch = dict(payload)
            if existing.get("state") == "closed":
                patch["state"] = "open"
            self.client.patch(self._url(f"/issues/{number}"), headers=self.headers, json=patch).raise_for_status()
            return number
        resp = self.client.post(self._url("/issues"), headers=self.headers, json=payload)
        resp.raise_for_status()
        return int(resp.json()["number"])

    def notify(self, result: RunResult) -> dict[str, int]:
        numbers: dict[str, int] = {}
        for e in result.alert_events:
            numbers[e.item_key] = self.notify_event(e)
        self.notify_health(result.health_events)
        return numbers
