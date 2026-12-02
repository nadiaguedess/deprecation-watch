"""Anthropic (Claude) adapter.

Sources (checked 2026-12-01):
- model-deprecations.md (required, text/markdown) at the canonical platform.claude.com host
  (the old docs host redirects). Model status table (Active / Deprecated / Retired / Legacy),
  deprecation date, tentative retirement date, history tables with replacements, and the API
  parameter deprecations table.
- GET /v1/models (optional, only with ANTHROPIC_API_KEY): ``lifecycle`` (active|deprecated|retired),
  ``deprecated_at``, ``retires_at``. Retired models only appear when explicitly requested, so
  this adapter does not ask for them. A past ``retires_at`` on a ``deprecated`` model means a
  delayed retirement, not a retired model: the retired signal is ``lifecycle``.

Rules:
- "Not sooner than <date>" is a floor commitment, NOT a shutdown date (no window is triggered).
- "To be announced" / "N/A" mean no date.
- Dates apply to the Claude API / Anthropic-operated platforms. Cloud-partner calendars are out of
  scope in v1.
"""

from __future__ import annotations

import json
import re

from ..collect import CollectContext, FetchResult
from ..models import Finding, Snapshot
from ..textutil import MdTable, backtick_ids, parse_date, parse_tables, strip_md
from .base import Source, env_value, health_for_failed, merge_findings

DEPRECATIONS_URL = "https://platform.claude.com/docs/en/about-claude/model-deprecations.md"
MODELS_URL = "https://api.anthropic.com/v1/models"
ANTHROPIC_VERSION = "2023-06-01"  # value shown in the official List Models docs

_NO_DATE = re.compile(r"\b(to be announced|tba|tbd|n/?a|none)\b", re.I)
_NOT_SOONER = re.compile(r"not\s+sooner\s+than", re.I)

STATE_MAP = {
    "active": "active",
    "legacy": "active",
    "deprecated": "deprecated",
    "retired": "shutdown",
    "retire": "shutdown",
}


def _ids(cell: str) -> list[str]:
    ids = backtick_ids(cell)
    if ids:
        return ids
    plain = strip_md(cell)
    return [plain] if plain and " " not in plain else []


def _retirement(cell: str) -> tuple[str | None, str]:
    """(shutdown_date, note) for a retirement cell, honoring 'Not sooner than' and TBA."""
    text = strip_md(cell)
    if not text:
        return None, ""
    if _NOT_SOONER.search(text):
        floor = parse_date(text)
        return None, f"not sooner than {floor}" if floor else "not sooner than (no date)"
    if _NO_DATE.search(text) and not parse_date(text):
        return None, "retirement date to be announced"
    return parse_date(text), ""


class AnthropicAdapter:
    name = "anthropic"
    display_name = "Anthropic"
    sources = (
        Source("model_deprecations", DEPRECATIONS_URL, "markdown", True, (),
               "Model status, retirement dates, replacements, API parameter deprecations"),
        Source("models", MODELS_URL, "json", False, ("ANTHROPIC_API_KEY",),
               "List models API: lifecycle, deprecated_at, retires_at"),
    )

    def collect(self, ctx: CollectContext) -> dict[str, FetchResult]:
        out = {"model_deprecations": ctx.fetch(DEPRECATIONS_URL)}
        key = env_value(ctx, ("ANTHROPIC_API_KEY",))
        if key:
            out["models"] = ctx.fetch(MODELS_URL, {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION})
        return out

    def parse(self, payloads: dict[str, FetchResult]) -> Snapshot:
        snap = Snapshot(self.name)
        by_key = {s.key: s for s in self.sources}
        findings: list[Finding] = []

        md = payloads.get("model_deprecations")
        if md is None or not md.ok:
            snap.health.append(health_for_failed(self.name, by_key["model_deprecations"], md))
        else:
            parsed, status_rows = self.parse_md(md.text)
            if status_rows == 0:
                snap.health.append(
                    health_for_failed(
                        self.name, by_key["model_deprecations"],
                        FetchResult(md.url, False, md.status, error="no model status rows parsed (layout change?)"),
                    )
                )
            else:
                snap.healthy_sources.add("model_deprecations")
            findings += parsed

        models = payloads.get("models")
        if models is not None:
            if models.ok:
                try:
                    catalog, extra = self.parse_models(json.loads(models.text))
                    snap.catalog_ids = catalog
                    findings += extra
                    snap.healthy_sources.add("models")
                except (ValueError, TypeError, KeyError, AttributeError) as exc:
                    snap.health.append(
                        health_for_failed(self.name, by_key["models"],
                                          FetchResult(models.url, False, models.status, error=f"unexpected body: {exc}"))
                    )
            else:
                snap.health.append(health_for_failed(self.name, by_key["models"], models))

        snap.findings = merge_findings(findings)
        return snap

    # ------------------------------------------------------------------ markdown
    def parse_md(self, md: str) -> tuple[list[Finding], int]:
        status_findings: list[Finding] = []
        history: dict[str, tuple[str | None, str | None, str | None]] = {}  # id -> (retire, replacement, notice)
        params: list[Finding] = []
        status_rows = 0
        for t in parse_tables(md):
            if t.column("parameter"):
                params += self._parameter_rows(t)
            elif t.column("state", "status") and t.column("model"):
                rows = self._status_rows(t)
                status_rows += len(rows)
                status_findings += rows
            elif t.column("model") and t.column("replacement"):
                notice = parse_date(t.heading)
                model_col = t.column("deprecated model", "model", exclude=("replacement",))
                repl_col = t.column("replacement")
                date_col = t.column("retirement", "retire", "date")
                for row in t.rows:
                    repl = _ids(row.get(repl_col, ""))
                    retire, _ = _retirement(row.get(date_col, "")) if date_col else (None, "")
                    for mid in _ids(row.get(model_col, "")):
                        history[mid] = (retire, repl[0] if repl else None, notice)
        for f in status_findings:
            h = history.get(f.id)
            if h:
                retire, repl, notice = h
                f.replacement = f.replacement or repl
                f.notice_date = f.notice_date or notice
                if not f.shutdown_date and retire and "not sooner than" not in f.notes:
                    f.shutdown_date = retire
        known = {f.id for f in status_findings}
        for mid, (retire, repl, notice) in history.items():
            if mid not in known:
                status_findings.append(
                    Finding(self.name, "model", mid, status="deprecated", shutdown_date=retire, notice_date=notice,
                            replacement=repl, notes="from deprecation history", source="model_deprecations",
                            source_url=DEPRECATIONS_URL)
                )
        return status_findings + params, status_rows

    def _status_rows(self, t: MdTable) -> list[Finding]:
        model_col = t.column("api model name", "model name", "model")
        state_col = t.column("state", "status")
        dep_col = t.column("deprecated", exclude=("model",))
        ret_col = t.column("retirement", "retire")
        out = []
        for row in t.rows:
            ids = _ids(row.get(model_col, ""))
            if not ids:
                continue
            state_txt = strip_md(row.get(state_col, "")).lower()
            status = next((v for k, v in STATE_MAP.items() if k in state_txt), "unknown")
            shutdown, note = _retirement(row.get(ret_col, "")) if ret_col else (None, "")
            notes = [note] if note else []
            if "legacy" in state_txt:
                notes.append("legacy")
            out.append(
                Finding(
                    provider=self.name, kind="model", id=ids[0], aliases=ids[1:], status=status,
                    shutdown_date=shutdown,
                    notice_date=parse_date(row.get(dep_col, "")) if dep_col else None,
                    notes="; ".join(notes), source="model_deprecations", source_url=DEPRECATIONS_URL,
                )
            )
        return out

    def _parameter_rows(self, t: MdTable) -> list[Finding]:
        p_col = t.column("parameter")
        state_col = t.column("state", "status")
        dep_col = t.column("deprecated", exclude=("parameter",))
        rem_col = t.column("removal", "retirement", "removed", "end")
        repl_col = t.column("replacement", "alternative", "migration")
        out = []
        for row in t.rows:
            ids = _ids(row.get(p_col, ""))
            if not ids:
                continue
            state_txt = strip_md(row.get(state_col, "")).lower() if state_col else "deprecated"
            status = next((v for k, v in STATE_MAP.items() if k in state_txt), "deprecated")
            if "removed" in state_txt:
                status = "shutdown"
            shutdown, note = _retirement(row.get(rem_col, "")) if rem_col else (None, "")
            repl = _ids(row.get(repl_col, "")) if repl_col else []
            out.append(
                Finding(
                    provider=self.name, kind="parameter", id=ids[0], aliases=ids[1:], status=status,
                    shutdown_date=shutdown, notice_date=parse_date(row.get(dep_col, "")) if dep_col else None,
                    replacement=repl[0] if repl else None, notes=note, source="model_deprecations",
                    source_url=DEPRECATIONS_URL,
                )
            )
        return out

    # ------------------------------------------------------------------ API
    def parse_models(self, data: dict) -> tuple[set[str], list[Finding]]:
        items = data["data"]
        if not isinstance(items, list):
            raise ValueError("models.data is not a list")
        ids: set[str] = set()
        extra: list[Finding] = []
        for m in items:
            mid = m["id"]
            ids.add(mid)
            lifecycle = (m.get("lifecycle") or "active").lower()
            if lifecycle == "active":
                continue
            retires = parse_date(str(m.get("retires_at") or ""))
            note = "lifecycle from List models API"
            if lifecycle == "deprecated" and retires:
                note += "; a past retires_at means a delayed retirement, not a retired model"
            extra.append(
                Finding(
                    provider=self.name, kind="model", id=mid,
                    status="shutdown" if lifecycle == "retired" else "deprecated",
                    shutdown_date=retires, notice_date=parse_date(str(m.get("deprecated_at") or "")),
                    notes=note, source="models", source_url=MODELS_URL,
                )
            )
        return ids, extra
