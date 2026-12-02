"""Stdout notifier: always available; the destination of --dry-run and of local runs."""

from __future__ import annotations

import json
import sys
from typing import TextIO

from ..engine import RunResult, render_json, render_markdown


def emit(result: RunResult, fmt: str = "markdown", stream: TextIO | None = None) -> None:
    out = stream or sys.stdout
    if fmt == "json":
        out.write(json.dumps(render_json(result), indent=2, ensure_ascii=False) + "\n")
    else:
        out.write(render_markdown(result))
