"""Load and validate the projects map (projects.yaml)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .providers.registry import provider_ids

DEFAULT_WINDOWS = [60, 30, 14, 7]


class ProjectsError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("invalid projects map:\n- " + "\n- ".join(errors))
        self.errors = errors


@dataclass
class Project:
    id: str
    name: str
    owner: str | None
    watch: dict[str, dict[str, list[str]]]  # provider -> {"models": [...], "endpoints": [...]}


@dataclass
class ProjectsConfig:
    window_days: list[int]
    timezone: str
    alerts: dict[str, bool]
    projects: list[Project] = field(default_factory=list)

    def watched(self, provider: str) -> list[tuple[Project, str, str]]:
        """(project, kind, id) for every item a project declares for this provider."""
        out = []
        for p in self.projects:
            block = p.watch.get(provider) or {}
            for kind_key, kind in (("models", "model"), ("endpoints", "endpoint")):
                for item in block.get(kind_key, []) or []:
                    out.append((p, kind, item))
        return out


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "project"


def validate(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["the file must be a YAML mapping"]
    known = set(provider_ids())

    win_key = "window_days" if "window_days" in data else ("windows_days" if "windows_days" in data else None)
    if win_key:
        win = data[win_key]
        if not isinstance(win, list) or not win:
            errors.append(f"{win_key}: must be a non-empty list of positive integers")
        else:
            for w in win:
                if not isinstance(w, int) or isinstance(w, bool) or w <= 0:
                    errors.append(f"{win_key}: {w!r} is not a positive integer")

    alerts = data.get("alerts", {})
    if alerts is not None and not isinstance(alerts, dict):
        errors.append("alerts: must be a mapping")
    elif isinstance(alerts, dict):
        for k, v in alerts.items():
            if k not in ("github_issue", "webhook", "console"):
                errors.append(f"alerts.{k}: unknown alert channel")
            elif not isinstance(v, bool):
                errors.append(f"alerts.{k}: must be true/false")

    projects = data.get("projects")
    if not isinstance(projects, list) or not projects:
        errors.append("projects: must be a non-empty list")
        return errors

    seen: set[str] = set()
    for i, p in enumerate(projects):
        where = f"projects[{i}]"
        if not isinstance(p, dict):
            errors.append(f"{where}: must be a mapping")
            continue
        name = p.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{where}: missing name")
            continue
        pid = p.get("id") or slugify(name)
        if not isinstance(pid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", pid):
            errors.append(f"{where}.id: {pid!r} is not a valid slug (lowercase letters, digits, . _ -)")
        if pid in seen:
            errors.append(f"{where}.id: duplicate id {pid!r}")
        seen.add(pid)
        owner = p.get("owner")
        if owner is not None and not isinstance(owner, str):
            errors.append(f"{where}.owner: must be a string")
        provs = p.get("providers")
        if not isinstance(provs, dict) or not provs:
            errors.append(f"{where} ({pid}): providers must be a non-empty mapping")
            continue
        total = 0
        for prov, block in provs.items():
            if prov not in known:
                errors.append(f"{where}.providers.{prov}: unknown provider (known: {', '.join(sorted(known))})")
                continue
            if not isinstance(block, dict):
                errors.append(f"{where}.providers.{prov}: must be a mapping with models and/or endpoints")
                continue
            for k, v in block.items():
                if k not in ("models", "endpoints"):
                    errors.append(f"{where}.providers.{prov}.{k}: only 'models' and 'endpoints' are allowed")
                    continue
                if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                    errors.append(f"{where}.providers.{prov}.{k}: must be a list of non-empty strings")
                    continue
                total += len(v)
        if total == 0:
            errors.append(f"{where} ({pid}): empty project (no models or endpoints declared)")
    return errors


def parse(data: dict[str, Any]) -> ProjectsConfig:
    windows = data.get("window_days", data.get("windows_days")) or DEFAULT_WINDOWS
    projects = []
    for p in data["projects"]:
        watch = {
            prov: {k: [str(x).strip() for x in (v or [])] for k, v in (block or {}).items()}
            for prov, block in (p.get("providers") or {}).items()
        }
        projects.append(Project(p.get("id") or slugify(p["name"]), p["name"], p.get("owner"), watch))
    alerts = {"github_issue": True, "webhook": False, "console": True}
    alerts.update(data.get("alerts") or {})
    return ProjectsConfig(sorted({int(w) for w in windows}, reverse=True), str(data.get("timezone", "UTC")),
                          alerts, projects)


def load(path: Path) -> ProjectsConfig:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProjectsError([f"{path}: file not found"]) from None
    except yaml.YAMLError as exc:
        raise ProjectsError([f"{path}: invalid YAML ({exc})"]) from None
    errors = validate(data)
    if errors:
        raise ProjectsError(errors)
    return parse(data)
