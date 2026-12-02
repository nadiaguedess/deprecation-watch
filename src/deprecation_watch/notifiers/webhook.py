"""Optional webhook / Telegram notifier. Opt-in through environment variables only.

- ``WEBHOOK_URL`` (alias ``ALERT_WEBHOOK_URL``): POST of a standard JSON payload.
  Discord and Slack incoming-webhook URLs are detected by host and get their native body.
  ``WEBHOOK_PRESET`` (generic | discord | slack | n8n) can force the format; n8n / WhatsApp
  bridges receive the same clean JSON as ``generic``.
- ``TELEGRAM_BOT_TOKEN`` + ``TELEGRAM_CHAT_ID``: Bot API ``sendMessage``.
With nothing configured, this notifier does nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import httpx

from ..engine import RunResult
from ..models import Event

TELEGRAM_API = "https://api.telegram.org"


def standard_payload(e: Event) -> dict[str, Any]:
    f = e.finding
    return {
        "event_code": e.code,
        "severity": e.severity,
        "provider": e.provider,
        "item": e.item_id,
        "kind": f.kind if f else ("model" if e.code == "watched_item_missing" else None),
        "status": f.status if f else None,
        "shutdown_date": f.shutdown_date if f else None,
        "days_left": e.days_left,
        "replacement": f.replacement if f else None,
        "source_url": (f.source_url if f else (e.health.source_url if e.health else None)),
        "projects": [p.to_dict() for p in e.projects],
        "key": e.key,
        "message": e.message,
    }


def detect_preset(url: str, forced: str | None = None) -> str:
    if forced:
        return forced.lower()
    host = urlparse(url).hostname or ""
    if host.endswith("discord.com") or host.endswith("discordapp.com"):
        return "discord"
    if host == "hooks.slack.com":
        return "slack"
    return "generic"


def body_for(preset: str, e: Event) -> dict[str, Any]:
    if preset == "discord":
        return {"content": e.message[:1900]}
    if preset == "slack":
        return {"text": e.message}
    return standard_payload(e)  # generic, n8n, whatsapp bridges


class WebhookNotifier:
    def __init__(
        self,
        url: str | None = None,
        preset: str | None = None,
        telegram_token: str | None = None,
        telegram_chat_id: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.url = url
        self.preset = detect_preset(url, preset) if url else None
        self.telegram_token = telegram_token
        self.telegram_chat_id = telegram_chat_id
        self.client = client or httpx.Client(timeout=20.0)

    @classmethod
    def from_env(cls, env: Mapping[str, str], client: httpx.Client | None = None) -> WebhookNotifier | None:
        url = env.get("WEBHOOK_URL") or env.get("ALERT_WEBHOOK_URL") or None
        tg_token, tg_chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
        if not url and not (tg_token and tg_chat):
            return None
        return cls(url, env.get("WEBHOOK_PRESET") or None, tg_token or None, tg_chat or None, client)

    @property
    def enabled(self) -> bool:
        return bool(self.url or (self.telegram_token and self.telegram_chat_id))

    def send(self, e: Event) -> None:
        if self.url:
            self.client.post(self.url, json=body_for(self.preset or "generic", e)).raise_for_status()
        if self.telegram_token and self.telegram_chat_id:
            self.client.post(
                f"{TELEGRAM_API}/bot{self.telegram_token}/sendMessage",
                json={"chat_id": self.telegram_chat_id, "text": e.message[:4000], "disable_web_page_preview": True},
            ).raise_for_status()

    def notify(self, result: RunResult) -> int:
        sent = 0
        for e in result.alert_events + result.health_events:
            self.send(e)
            sent += 1
        return sent
