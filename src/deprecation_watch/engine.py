"""collect -> parse -> cross with projects.yaml -> dedupe -> (notify is done by the CLI).

Deterministic: no LLM, no randomness. Days left = shutdown_date - as_of (dates, not datetimes).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from .collect import CollectContext
from .models import Event, Finding, HealthWarning, ProjectHit, Snapshot, normalize_id
from .projects import Project, ProjectsConfig
from .providers.base import ProviderAdapter
from .state import State

EXIT_OK = 0
EXIT_EVENTS = 10
EXIT_HEALTH = 20

DISPLAY = {"openai": "OpenAI", "anthropic": "Anthropic", "google": "Google Gemini", "xai": "xAI"}
KIND_LABEL = {"model": "model", "endpoint": "endpoint", "feature": "feature", "parameter": "API parameter"}
_METHOD = re.compile(r"^(get|post|put|patch|delete)\s+", re.I)


@dataclass
class RunResult:
    as_of: date
    events: list[Event]
    snapshots: dict[str, Snapshot]
    keys_to_mark: dict[str, list[str]] = field(default_factory=dict)  # event key -> extra keys to mark

    @property
    def health_events(self) -> list[Event]:
        return [e for e in self.events if e.code == "source_health_warning"]

    @property
    def alert_events(self) -> list[Event]:
        return [e for e in self.events if e.code != "source_health_warning" and not e.suppressed]

    @property
    def exit_code(self) -> int:
        if self.health_events:
            return EXIT_HEALTH
        if self.alert_events:
            return EXIT_EVENTS
        return EXIT_OK


# --------------------------------------------------------------------------- collect
def collect_snapshots(adapters: Iterable[ProviderAdapter], ctx: CollectContext) -> dict[str, Snapshot]:
    """Run every adapter; one sick provider never stops the others."""
    out: dict[str, Snapshot] = {}
    for adapter in adapters:
        try:
            payloads = adapter.collect(ctx)
            snap = adapter.parse(payloads)
        except Exception as exc:  # defensive: a broken adapter becomes a health warning
            snap = Snapshot(adapter.name)
            snap.health.append(HealthWarning(adapter.name, "adapter", "", f"adapter crashed: {type(exc).__name__}: {exc}"))
        out[adapter.name] = snap
    return out


# --------------------------------------------------------------------------- matching
def _norm_endpoint(v: str) -> str:
    return normalize_id(_METHOD.sub("", v.strip()))


def item_matches(finding: Finding, kind: str, watched: str) -> bool:
    if kind == "endpoint" or watched.strip().startswith("/"):
        w = _norm_endpoint(watched).rstrip("/")
        for k in [finding.id, *finding.aliases]:
            fk = _norm_endpoint(k).rstrip("/")
            if fk == w or fk.startswith(w + "/"):
                return True
        return False
    return normalize_id(watched) in finding.match_keys()


def _plural(n: int) -> str:
    return f"{n} day" if abs(n) == 1 else f"{n} days"


def severity_for(code: str, days: int | None) -> str:
    if code in ("overdue", "watched_item_missing"):
        return "critical"
    if code == "source_health_warning":
        return "warning"
    if days is None:
        return "info"
    if days <= 7:
        return "critical"
    if days <= 30:
        return "warning"
    return "info"


def window_for(days: int, windows: list[int]) -> int | None:
    inside = [w for w in windows if days <= w]
    return min(inside) if inside else None


# --------------------------------------------------------------------------- messages
def render_event(e: Event) -> str:
    title = f"deprecation-watch · {e.code}"
    disp = DISPLAY.get(e.provider, e.provider)
    lines = [title, ""]
    f = e.finding
    if e.code == "source_health_warning" and e.health:
        h = e.health
        lines.append(f"{disp} source `{h.source}` is unhealthy: {h.reason}.")
        lines.append("The last good state is kept and nothing from this source is treated as removed.")
        if h.source_url:
            lines.append(f"Source: {h.source_url}")
        return "\n".join(lines) + "\n"
    if e.code == "watched_item_missing":
        lines.append(f"{disp} model `{e.item_id}` is no longer listed by the official models API.")
        lines.append("It may have been retired or renamed. Check the provider docs before the next deploy.")
    elif f is not None:
        kind = KIND_LABEL.get(f.kind, f.kind)
        d = f.shutdown_date
        if f.status == "rerouted":
            when = f" on {d} ({_plural(e.days_left)})" if d and e.days_left is not None and e.days_left > 0 else (
                f" since {d}" if d else "")
            lines.append(
                f"{disp} {kind} `{f.id}` is being re-routed{when}: the slug may keep resolving, "
                "but the underlying model, price or behavior changes."
            )
        elif e.code == "shutdown_date_changed":
            tail = f" ({_plural(e.days_left)})" if e.days_left is not None else ""
            lines.append(
                f"{disp} {kind} `{f.id}` shutdown date changed from {e.previous_shutdown_date or 'none'} "
                f"to {d or 'none'}{tail}."
            )
        elif d and e.days_left is not None and e.days_left <= 0:
            ago = -e.days_left
            lines.append(
                f"{disp} {kind} `{f.id}` was scheduled to shut down on {d}"
                + (f" ({_plural(ago)} ago)." if ago else " (today).")
            )
        elif d and e.days_left is not None:
            lines.append(f"{disp} {kind} `{f.id}` shuts down on {d} ({_plural(e.days_left)}).")
        else:
            lines.append(f"{disp} {kind} `{f.id}` is {f.status}; no shutdown date announced yet.")
        if f.replacement:
            lines.append(f"Recommended replacement: `{f.replacement}`.")
        if f.notes and f.source in ("deprecations", "model_deprecations") and len(f.notes) <= 160:
            lines.append(f"Note: {f.notes}.")
        lines.append(f"Source: {f.source_url}")
    lines += ["", "Projects at risk:"]
    for p in e.projects:
        if e.code == "watched_item_missing":
            tail = "uses an id the catalog no longer lists"
        elif p.days_left is None:
            tail = "affected (no date yet)"
        elif p.days_left <= 0:
            tail = "past the shutdown date" if p.days_left < 0 else "breaks today"
        elif f is not None and f.status == "rerouted":
            tail = f"behavior changes in {_plural(p.days_left)}"
        else:
            tail = f"breaks in {_plural(p.days_left)}"
        lines.append(f"- {p.name} (`{p.project_id}`) — {tail}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- evaluate
def _hits(projects: list[Project], days: int | None) -> list[ProjectHit]:
    return [ProjectHit(p.id, p.name, p.owner, days) for p in projects]


def evaluate(snapshots: dict[str, Snapshot], cfg: ProjectsConfig, state: State, as_of: date) -> RunResult:
    events: list[Event] = []
    extra_marks: dict[str, list[str]] = {}

    for provider, snap in snapshots.items():
        for h in snap.health:
            ev = Event(
                code="source_health_warning", provider=provider, item_id=h.source,
                key=f"{provider}|health|{h.source}|{as_of.isoformat()}", item_key=f"{provider}:source-health",
                severity="warning", message="", health=h,
            )
            ev.message = render_event(ev)
            events.append(ev)

        watched = cfg.watched(provider)
        if not watched:
            continue

        covered_ids: set[str] = set()
        for f in snap.findings:
            projects: list[Project] = []
            for proj, kind, item in watched:
                if item_matches(f, kind, item) and proj not in projects:
                    projects.append(proj)
                    covered_ids.add(normalize_id(item))
            if not projects:
                continue
            if f.status == "active" and not f.shutdown_date:
                continue
            days = (date.fromisoformat(f.shutdown_date) - as_of).days if f.shutdown_date else None
            item_key = f"{provider}:{f.id}"
            prev = state.items.get(item_key)
            window = window_for(days, cfg.window_days) if days is not None and days > 0 else None
            if days is not None and days <= 0:
                wos = "overdue"
                base_code = "overdue"
            elif window is not None:
                wos = f"window-{window}"
                base_code = "window_entered"
            else:
                wos = f"status-{f.status}"
                base_code = "new_deprecation"
            base_key = f"{provider}|{f.id}|{f.shutdown_date or 'none'}|{wos}"
            code, key, prev_date = base_code, base_key, None
            if prev is not None and prev.get("shutdown_date") != f.shutdown_date:
                code = "shutdown_date_changed"
                prev_date = prev.get("shutdown_date")
                key = f"{provider}|{f.id}|{f.shutdown_date or 'none'}|changed-from-{prev_date or 'none'}"
                extra_marks[key] = [base_key]
            ev = Event(
                code=code, provider=provider, item_id=f.id, key=key, item_key=item_key,
                severity=severity_for(base_code if code == "shutdown_date_changed" else code, days),
                message="", finding=f, projects=_hits(projects, days), days_left=days, window=window,
                previous_shutdown_date=prev_date,
            )
            ev.suppressed = key in state.notified
            ev.message = render_event(ev)
            events.append(ev)

        # watched_item_missing: only from a HEALTHY catalog of this run
        if snap.catalog_ids is not None and "models" in snap.healthy_sources:
            catalog = {normalize_id(c) for c in snap.catalog_ids}
            missing: dict[str, list[Project]] = {}
            for proj, kind, item in watched:
                if kind != "model":
                    continue
                n = normalize_id(item)
                if n in catalog or n in covered_ids:
                    continue
                missing.setdefault(item, [])
                if proj not in missing[item]:
                    missing[item].append(proj)
            for item, projs in missing.items():
                key = f"{provider}|{item}|none|missing"
                ev = Event(
                    code="watched_item_missing", provider=provider, item_id=item, key=key,
                    item_key=f"{provider}:{item}", severity="critical", message="",
                    projects=_hits(projs, None),
                )
                ev.suppressed = key in state.notified
                ev.message = render_event(ev)
                events.append(ev)
    return RunResult(as_of, events, snapshots, extra_marks)


def run(
    adapters: Iterable[ProviderAdapter], ctx: CollectContext, cfg: ProjectsConfig, state: State, as_of: date
) -> RunResult:
    return evaluate(collect_snapshots(adapters, ctx), cfg, state, as_of)


def apply_to_state(state: State, result: RunResult, notified_ok: bool = True) -> State:
    """Record what was alerted plus the last known status of watched items (healthy data only)."""
    as_of = result.as_of.isoformat()
    for e in result.events:
        if e.code == "source_health_warning" or e.suppressed:
            continue
        if notified_ok:
            state.notified[e.key] = {"code": e.code, "as_of": as_of}
            for k in result.keys_to_mark.get(e.key, []):
                state.notified.setdefault(k, {"code": e.code, "as_of": as_of})
        if e.finding is not None:
            state.items[e.item_key] = {
                "status": e.finding.status, "shutdown_date": e.finding.shutdown_date, "as_of": as_of,
            }
    for provider, snap in result.snapshots.items():
        if snap.catalog_ids is not None and "models" in snap.healthy_sources:
            state.catalogs[provider] = sorted(snap.catalog_ids)
            present = {normalize_id(c) for c in snap.catalog_ids}
            for k in list(state.notified):
                parts = k.split("|")
                if len(parts) == 4 and parts[0] == provider and parts[3] == "missing" and normalize_id(parts[1]) in present:
                    del state.notified[k]
    return state


def render_markdown(result: RunResult, include_suppressed: bool = False) -> str:
    events = [e for e in result.events if include_suppressed or not e.suppressed]
    head = [
        f"# deprecation-watch report · {result.as_of.isoformat()}",
        "",
        f"- Alerts: {len(result.alert_events)}",
        f"- Source health warnings: {len(result.health_events)}",
        f"- Already notified (suppressed): {sum(1 for e in result.events if e.suppressed)}",
        f"- Exit code: {result.exit_code}",
        "",
    ]
    if not events:
        head.append("Nothing new. All watched items are quiet.")
        return "\n".join(head) + "\n"
    blocks = ["```\n" + e.message.rstrip() + "\n```" for e in events]
    return "\n".join(head) + "\n" + "\n\n".join(blocks) + "\n"


def render_json(result: RunResult) -> dict:
    return {
        "as_of": result.as_of.isoformat(),
        "exit_code": result.exit_code,
        "events": [e.to_dict() for e in result.events],
        "providers": {
            p: {
                "findings": len(s.findings),
                "healthy_sources": sorted(s.healthy_sources),
                "health": [h.to_dict() for h in s.health],
                "catalog_size": len(s.catalog_ids) if s.catalog_ids is not None else None,
            }
            for p, s in result.snapshots.items()
        },
    }
