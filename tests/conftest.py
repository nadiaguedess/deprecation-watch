"""Offline test helpers. Every HTTP call goes through httpx.MockTransport; real sockets are blocked."""

from __future__ import annotations

import json
import socket
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest

from deprecation_watch.collect import CollectContext
from deprecation_watch.providers import anthropic, google, openai, xai

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args, **kwargs):
        raise AssertionError("a test tried to open a real network connection")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY",
                "GITHUB_TOKEN", "GITHUB_REPOSITORY", "WEBHOOK_URL", "ALERT_WEBHOOK_URL",
                "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(var, raising=False)


def fixture_text(*parts: str) -> str:
    return FIX.joinpath(*parts).read_text(encoding="utf-8")


Route = tuple[int, str, str]  # status, body, content-type
MD = "text/markdown; charset=utf-8"
JSON = "application/json"


def happy_routes() -> dict[str, Route]:
    return {
        openai.DEPRECATIONS_URL: (200, fixture_text("openai", "deprecations.md"), MD),
        openai.OPENAPI_URL: (200, fixture_text("openai", "openapi-snippet.json"), "text/plain"),
        openai.CHANGELOG_URL: (200, fixture_text("openai", "changelog.md"), MD),
        anthropic.DEPRECATIONS_URL: (200, fixture_text("anthropic", "model-deprecations.md"), MD),
        google.DEPRECATIONS_URL: (200, fixture_text("google", "deprecations.md"), MD),
        google.CHANGELOG_URL: (200, fixture_text("google", "changelog.md"), MD),
        xai.RELEASE_NOTES_URL: (200, fixture_text("xai", "release-notes.md"), MD),
        xai.LLMS_TXT_URL: (200, fixture_text("xai", "llms.txt"), "text/plain"),
        "https://docs.grok.com/developers/migration/may-15-retirement.md":
            (200, fixture_text("xai", "may-15-retirement.md"), MD),
        "https://docs.grok.com/developers/migration/imagine-image-quality-nov-2.md":
            (200, fixture_text("xai", "imagine-image-quality-nov-2.md"), MD),
    }


@dataclass
class Recorder:
    routes: dict[str, Route | Callable[[httpx.Request], httpx.Response]]
    requests: list[httpx.Request] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        target = self.routes.get(url) or self.routes.get(url.split("?")[0])
        if target is None:
            return httpx.Response(404, text="not found")
        if callable(target):
            return target(request)
        status, body, ctype = target
        if status == -1:
            raise httpx.ConnectTimeout("timed out", request=request)
        return httpx.Response(status, text=body, headers={"content-type": ctype})

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def urls(self) -> list[str]:
        return [str(r.url) for r in self.requests]


def make_ctx(routes: dict | None = None, env: dict | None = None) -> tuple[CollectContext, Recorder]:
    rec = Recorder(dict(happy_routes() if routes is None else routes))
    return CollectContext(rec.client(), env or {}), rec


def json_body(request: httpx.Request) -> dict:
    return json.loads(request.content.decode("utf-8"))
