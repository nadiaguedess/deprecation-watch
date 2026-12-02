"""The ProviderAdapter contract and helpers shared by adapters.

An adapter knows everything about ONE provider's official sources (URLs, formats,
quirks). The engine never sees HTML/JSON/Markdown details: it only receives a
canonical ``Snapshot`` of ``Finding`` objects plus ``HealthWarning`` objects.

    collect(ctx) -> dict[str, FetchResult]   # network I/O only (mocked in tests)
    parse(payloads) -> Snapshot              # pure function, no I/O
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..collect import CollectContext, FetchResult
from ..models import Finding, HealthWarning, Snapshot
from ..textutil import backtick_ids, find_dates


@dataclass(frozen=True)
class Source:
    key: str
    url: str
    kind: str  # "markdown" | "json" | "text"
    required: bool = True
    needs_env: tuple[str, ...] = ()  # optional sources: only fetched when one of these env vars is set
    description: str = ""


@runtime_checkable
class ProviderAdapter(Protocol):
    name: str
    display_name: str
    sources: tuple[Source, ...]

    def collect(self, ctx: CollectContext) -> dict[str, FetchResult]: ...

    def parse(self, payloads: dict[str, FetchResult]) -> Snapshot: ...


def env_value(ctx: CollectContext, names: tuple[str, ...]) -> str | None:
    for n in names:
        v = ctx.env.get(n)
        if v:
            return v
    return None


def health_for_failed(provider: str, source: Source, result: FetchResult | None) -> HealthWarning:
    reason = result.error if result else "not fetched"
    return HealthWarning(provider, source.key, source.url, reason or "unexpected response")


def merge_findings(findings: list[Finding]) -> list[Finding]:
    """Merge findings with the same (kind, id): keep the first, fill missing fields from later ones."""
    out: dict[tuple[str, str], Finding] = {}
    for f in findings:
        k = (f.kind, f.id.lower())
        if k not in out:
            out[k] = f
            continue
        cur = out[k]
        cur.shutdown_date = cur.shutdown_date or f.shutdown_date
        cur.notice_date = cur.notice_date or f.notice_date
        cur.replacement = cur.replacement or f.replacement
        if cur.status in ("unknown", "active") and f.status not in ("unknown", "active"):
            cur.status = f.status
        for a in f.aliases:
            if a not in cur.aliases and a != cur.id:
                cur.aliases.append(a)
        if f.notes and f.notes not in cur.notes:
            cur.notes = f"{cur.notes} | {f.notes}".strip(" |")
    return list(out.values())


# --------------------------------------------------------------------------- narrative text
DEPRECATION_WORDS = re.compile(
    r"deprecat|retire|retirement|end[- ]of[- ]life|\bEOL\b|shut ?down|sunset|will be removed|no longer (?:be )?available",
    re.I,
)
REDIRECT_WORDS = re.compile(
    r"redirect|re-?rout|automatically (?:point|switch|map|upgrade|route)s?|will (?:now )?point to|alias(?:ed)? to|"
    r"will (?:now )?resolve to|served by",
    re.I,
)
_LIKELY_MODEL = re.compile(r"^[a-z][a-z0-9]*(?:[-.:/][a-z0-9]+)+$", re.I)


def narrative_findings(
    text_blocks: list[str], provider: str, source: str, source_url: str, notice_date: str | None = None
) -> list[Finding]:
    """Conservative extraction from release notes / changelogs / migration guides.

    A block becomes a finding only when it mentions deprecation/retirement words AND
    a backticked id. The shutdown date is the first date after a shutdown cue.
    Blocks that describe a slug redirect become ``rerouted`` (not a hard shutdown).
    """
    out: list[Finding] = []
    for block in text_blocks:
        if not DEPRECATION_WORDS.search(block):
            continue
        ids = [i for i in backtick_ids(block) if _LIKELY_MODEL.match(i) or i.startswith("/")]
        if not ids:
            continue
        rerouted = bool(REDIRECT_WORDS.search(block))
        shutdown = None
        m = DEPRECATION_WORDS.search(block)
        tail = block[m.start() :] if m else block
        dates = find_dates(tail) or find_dates(block)
        if dates:
            shutdown = dates[0][1].isoformat()
        replacement = None
        target_ids = ids
        if rerouted or re.search(r"\b(use|migrate to|replacement|replaced by|switch to|upgrade to)\b", block, re.I):
            # the last id after the redirect/migration cue is the replacement
            cue = REDIRECT_WORDS.search(block) or re.search(
                r"\b(use|migrate to|replacement|replaced by|switch to|upgrade to)\b", block, re.I
            )
            after = backtick_ids(block[cue.end() :]) if cue else []
            after = [a for a in after if a in ids]
            if after:
                replacement = after[0]
                target_ids = [i for i in ids if i != replacement] or ids
        for mid in target_ids:
            kind = "endpoint" if mid.startswith("/") else "model"
            out.append(
                Finding(
                    provider=provider,
                    kind=kind,
                    id=mid,
                    status="rerouted" if rerouted else "deprecated",
                    shutdown_date=shutdown,
                    notice_date=notice_date,
                    replacement=replacement,
                    notes=(block[:280] + ("…" if len(block) > 280 else "")),
                    source=source,
                    source_url=source_url,
                )
            )
    return merge_findings(out)


def make_snapshot(provider: str) -> Snapshot:
    return Snapshot(provider=provider)
