"""Command line interface.

    deprecation-watch check [--config projects.yaml] [--state state/seen.json] [--dry-run]
                            [--write-state] [--as-of YYYY-MM-DD] [--format json|markdown]
    deprecation-watch validate [--config projects.yaml]
    deprecation-watch providers

Exit codes of ``check``: 0 = quiet, 10 = new deprecation alerts, 20 = at least one source is
unhealthy (takes precedence), 2 = invalid usage / invalid projects map.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from . import __version__
from .collect import CollectContext, default_client
from .engine import apply_to_state, run
from .notifiers import console
from .notifiers.github_issue import GitHubIssueNotifier
from .notifiers.webhook import WebhookNotifier
from .projects import ProjectsError, load
from .providers.registry import all_adapters, provider_ids
from .state import load_state, save_state

DEFAULT_CONFIG = "projects.yaml"
FALLBACK_CONFIG = "projects.example.yaml"
DEFAULT_STATE = "state/seen.json"


def _resolve_config(path: str | None) -> Path:
    if path:
        return Path(path)
    p = Path(DEFAULT_CONFIG)
    return p if p.exists() else Path(FALLBACK_CONFIG)


def cmd_providers(out=None) -> int:
    out = out or sys.stdout
    for adapter in all_adapters():
        out.write(f"{adapter.name}  ({adapter.display_name})\n")
        for s in adapter.sources:
            opt = "required" if s.required else "optional"
            if s.needs_env:
                opt = f"optional, needs {' or '.join(s.needs_env)}"
            out.write(f"  - {s.key}: {s.url}  [{s.kind}, {opt}]\n")
    return 0


def cmd_validate(config: str | None, out=None) -> int:
    out = out or sys.stdout
    path = _resolve_config(config)
    try:
        cfg = load(path)
    except ProjectsError as exc:
        out.write(f"INVALID {path}\n")
        for e in exc.errors:
            out.write(f"  - {e}\n")
        return 2
    n_items = sum(len(cfg.watched(p)) for p in provider_ids())
    out.write(f"OK {path}: {len(cfg.projects)} projects, {n_items} watched items, windows {cfg.window_days}\n")
    return 0


def cmd_check(
    config: str | None,
    state_path: str,
    dry_run: bool,
    write_state: bool,
    as_of: str | None,
    fmt: str,
    env: Mapping[str, str],
    client_factory: Callable[[], httpx.Client] = default_client,
    out=None,
    err=None,
) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    path = _resolve_config(config)
    try:
        cfg = load(path)
    except ProjectsError as exc:
        err.write(str(exc) + "\n")
        return 2
    try:
        when = date.fromisoformat(as_of) if as_of else datetime.now(UTC).date()
    except ValueError:
        err.write(f"--as-of must be YYYY-MM-DD, got {as_of!r}\n")
        return 2

    state = load_state(Path(state_path))
    client = client_factory()
    try:
        result = run(all_adapters(), CollectContext(client, env), cfg, state, when)
        console.emit(result, fmt, out)
        if dry_run:
            if write_state:
                save_state(Path(state_path), apply_to_state(state, result, notified_ok=False))
            return result.exit_code

        ok = True
        if cfg.alerts.get("github_issue", True):
            gh = GitHubIssueNotifier.from_env(env, client)
            if gh is not None:
                try:
                    numbers = gh.notify(result)
                    state.issues.update(numbers)
                except httpx.HTTPError as exc:
                    ok = False
                    err.write(f"github_issue notifier failed: {exc}\n")
        if cfg.alerts.get("webhook", False):
            wh = WebhookNotifier.from_env(env, client)
            if wh is not None:
                try:
                    wh.notify(result)
                except httpx.HTTPError as exc:
                    ok = False
                    err.write(f"webhook notifier failed: {exc}\n")
        save_state(Path(state_path), apply_to_state(state, result, notified_ok=ok))
        return result.exit_code
    finally:
        client.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="deprecation-watch", description=__doc__.splitlines()[0])
    p.add_argument("--version", action="version", version=f"deprecation-watch {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="collect official sources and alert on watched items")
    c.add_argument("--config", default=None, help="projects map (default: projects.yaml, else projects.example.yaml)")
    c.add_argument("--state", default=DEFAULT_STATE)
    c.add_argument("--dry-run", action="store_true", help="print only: no issue, no webhook, no state write")
    c.add_argument("--write-state", action="store_true", help="with --dry-run, persist item status (not notifications)")
    c.add_argument("--as-of", default=None, help="reference date YYYY-MM-DD (default: today in UTC)")
    c.add_argument("--format", choices=("markdown", "json"), default="markdown")
    v = sub.add_parser("validate", help="validate the projects map")
    v.add_argument("--config", default=None)
    sub.add_parser("providers", help="list registered provider adapters and their sources")
    return p


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    client_factory: Callable[[], httpx.Client] = default_client,
) -> int:
    args = build_parser().parse_args(argv)
    env = dict(os.environ) if env is None else env
    if args.cmd == "providers":
        return cmd_providers()
    if args.cmd == "validate":
        return cmd_validate(args.config)
    if args.cmd == "check":
        return cmd_check(args.config, args.state, args.dry_run, args.write_state, args.as_of, args.format, env,
                         client_factory)
    return 2


if __name__ == "__main__":
    sys.exit(main())
