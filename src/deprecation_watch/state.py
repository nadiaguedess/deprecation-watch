"""state/seen.json: dedupe keys and the last known status of watched items.

Layout::

    {
      "version": 1,
      "notified": {"<event key>": {"code": "...", "as_of": "YYYY-MM-DD"}},
      "items":    {"<provider>:<id>": {"status": "...", "shutdown_date": "..." | null, "as_of": "..."}},
      "catalogs": {"<provider>": ["id", ...]},   # last HEALTHY catalog only
      "issues":   {"<provider>:<id>": 123}       # GitHub issue number per item (when known)
    }

Writes are atomic (temp file in the same folder + os.replace).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class State:
    notified: dict[str, dict[str, Any]] = field(default_factory=dict)
    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    catalogs: dict[str, list[str]] = field(default_factory=dict)
    issues: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "notified": dict(sorted(self.notified.items())),
            "items": dict(sorted(self.items.items())),
            "catalogs": {k: sorted(v) for k, v in sorted(self.catalogs.items())},
            "issues": dict(sorted(self.issues.items())),
        }


def load_state(path: Path) -> State:
    p = Path(path)
    if not p.exists():
        return State()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return State()
    return State(
        notified=dict(data.get("notified") or {}),
        items=dict(data.get("items") or {}),
        catalogs={k: list(v) for k, v in (data.get("catalogs") or {}).items()},
        issues={k: int(v) for k, v in (data.get("issues") or {}).items()},
    )


def save_state(path: Path, state: State) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".seen.", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
