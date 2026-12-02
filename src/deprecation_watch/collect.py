"""HTTP fetching with a single injectable httpx.Client (tests use httpx.MockTransport)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

import httpx

USER_AGENT = "deprecation-watch/0.1 (+https://github.com/nadiaguedess/deprecation-watch)"
DEFAULT_TIMEOUT = 20.0


@dataclass
class FetchResult:
    url: str
    ok: bool
    status: int | None = None
    text: str = ""
    content_type: str = ""
    error: str = ""

    def json(self) -> object:
        import json

        return json.loads(self.text)


@dataclass
class CollectContext:
    client: httpx.Client
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))

    def fetch(self, url: str, headers: Mapping[str, str] | None = None) -> FetchResult:
        try:
            resp = self.client.get(url, headers=dict(headers or {}), follow_redirects=True)
        except httpx.HTTPError as exc:
            return FetchResult(url, False, None, "", "", f"{type(exc).__name__}: {exc}")
        ctype = resp.headers.get("content-type", "")
        if resp.status_code >= 400:
            return FetchResult(url, False, resp.status_code, "", ctype, f"HTTP {resp.status_code}")
        text = resp.text
        if not text.strip():
            return FetchResult(url, False, resp.status_code, "", ctype, "empty body")
        return FetchResult(url, True, resp.status_code, text, ctype)


def default_client(timeout: float = DEFAULT_TIMEOUT) -> httpx.Client:
    return httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT})
