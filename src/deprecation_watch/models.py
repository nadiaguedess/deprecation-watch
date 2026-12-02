"""Canonical data types shared by every provider adapter and by the engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

KINDS = ("model", "endpoint", "feature", "parameter")
STATUSES = ("active", "deprecated", "shutdown", "restricted", "rerouted", "unknown")

EVENT_CODES = (
    "new_deprecation",
    "window_entered",
    "shutdown_date_changed",
    "overdue",
    "watched_item_missing",
    "source_health_warning",
)


def normalize_id(value: str) -> str:
    """Normalize a model/endpoint id for matching (case-insensitive, `/v1` prefix optional)."""
    v = value.strip().strip("`").strip().lower()
    if v.startswith("models/"):
        v = v[len("models/") :]
    if v.startswith("/v1/"):
        v = v[3:]
    elif v == "/v1":
        v = "/"
    return v


@dataclass
class Finding:
    provider: str
    kind: str
    id: str
    aliases: list[str] = field(default_factory=list)
    status: str = "unknown"
    shutdown_date: str | None = None  # YYYY-MM-DD
    notice_date: str | None = None  # YYYY-MM-DD
    replacement: str | None = None
    notes: str = ""
    source: str = ""
    source_url: str = ""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"invalid kind: {self.kind}")
        if self.status not in STATUSES:
            raise ValueError(f"invalid status: {self.status}")

    def match_keys(self) -> set[str]:
        return {normalize_id(x) for x in [self.id, *self.aliases] if x}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HealthWarning:
    provider: str
    source: str
    source_url: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Snapshot:
    """What one adapter produced in one run."""

    provider: str
    findings: list[Finding] = field(default_factory=list)
    health: list[HealthWarning] = field(default_factory=list)
    # ids returned by an official catalog API (only when an optional key is set and the call was healthy)
    catalog_ids: set[str] | None = None
    # sources that parsed fine in this run (used to protect the last good state of sick sources)
    healthy_sources: set[str] = field(default_factory=set)

    @property
    def healthy(self) -> bool:
        return not self.health


@dataclass
class ProjectHit:
    project_id: str
    name: str
    owner: str | None
    days_left: int | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Event:
    code: str
    provider: str
    item_id: str
    key: str  # dedupe key: provider|item_id|shutdown_date|window_or_status
    item_key: str  # provider:item_id (one GitHub issue per item)
    severity: str  # info | warning | critical
    message: str
    finding: Finding | None = None
    projects: list[ProjectHit] = field(default_factory=list)
    days_left: int | None = None
    window: int | None = None
    previous_shutdown_date: str | None = None
    health: HealthWarning | None = None
    suppressed: bool = False  # already notified with the same key

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "provider": self.provider,
            "item_id": self.item_id,
            "key": self.key,
            "severity": self.severity,
            "days_left": self.days_left,
            "window": self.window,
            "previous_shutdown_date": self.previous_shutdown_date,
            "suppressed": self.suppressed,
            "finding": self.finding.to_dict() if self.finding else None,
            "projects": [p.to_dict() for p in self.projects],
            "health": self.health.to_dict() if self.health else None,
            "message": self.message,
        }
