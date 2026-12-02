"""T07 — sanitization: the public project must not leak private names, machine paths or secrets.

The denylist is assembled from fragments so this file does not trip its own scan.
"""

from __future__ import annotations

import re
from pathlib import Path

from .conftest import ROOT

SKIP_DIRS = {".venv", "venv", "__pycache__", ".pytest_cache", ".git", "build", "dist"}
# Local, gitignored files the developer may keep on disk (not part of the public tree).
SKIP_FILES = {"projects.yaml", ".env"}

DENYLIST = [
    "Wave" + " Quantum",
    "Wave" + "Quantum",
    "WAVE" + "QUANTUM" + "WhatsApp",
    "WAVE" + "QUANTUM" + "Funil",
    "Wave" + "QuantumAPI",
    "Wa" + "vy",
    "C:" + "\\" + "Users" + "\\" + "nadia",
    "C:" + "/Users/" + "nadia",
    "/Users/" + "nadia",
    "C:" + "\\" + "wa" + "mp64",
    "wamp" + "64",
    "Backup" + " Toshiba",
]

KEY_PATTERNS = [
    re.compile("sk-" + r"(?!ant-)[A-Za-z0-9_\-]{20,}"),
    re.compile("sk-" + "ant-" + r"[A-Za-z0-9_\-]{10,}"),
    re.compile("AI" + "za" + r"[0-9A-Za-z_\-]{30,}"),
    re.compile("xai" + "-" + r"[A-Za-z0-9]{20,}"),
    re.compile("gh" + r"[pousr]_[A-Za-z0-9]{30,}"),
]

SECRET_VARS = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY",
               "WEBHOOK_URL", "ALERT_WEBHOOK_URL", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GITHUB_TOKEN"]
ASSIGN = re.compile(
    r"""^\s*(?:export\s+|set\s+|\$env:)?["']?(""" + "|".join(SECRET_VARS) + r""")["']?\s*[:=]\s*(.*?)\s*,?\s*$"""
)


def project_files() -> list[Path]:
    out = []
    for p in ROOT.rglob("*"):
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in p.relative_to(ROOT).parts):
            continue
        if p.name in SKIP_FILES:
            continue
        if p.is_file():
            out.append(p)
    return out


def allowed_value(value: str) -> bool:
    v = value.strip().strip("\"'")
    return v == "" or v.startswith("${{") or v.startswith("$") or (v.startswith("<") and v.endswith(">"))


def test_no_private_names_paths_or_keys():
    problems = []
    for path in project_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(ROOT).as_posix()
        low = text.lower()
        for word in DENYLIST:
            if word.lower() in low:
                problems.append(f"{rel}: forbidden term {word!r}")
        for pat in KEY_PATTERNS:
            for m in pat.finditer(text):
                problems.append(f"{rel}: looks like a real key ({m.group(0)[:8]}…)")
        for n, line in enumerate(text.splitlines(), 1):
            m = ASSIGN.match(line)
            if m and not allowed_value(m.group(2)):
                problems.append(f"{rel}:{n}: {m.group(1)} has a filled value")
    assert problems == [], "\n".join(problems)


def test_no_secret_files_in_project():
    names = {p.name for p in project_files()}
    assert ".env" not in names
    assert "secrets.json" not in names
    assert not any(n.startswith("appsettings") and n.endswith(".json") for n in names)
    assert ".env.example" in names


def test_env_example_has_names_only():
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            name, _, value = line.partition("=")
            assert value == "", f"{name} must be empty in .env.example"


def test_example_map_is_fictional():
    text = (ROOT / "projects.example.yaml").read_text(encoding="utf-8")
    ids = re.findall(r"^\s*- id: (\S+)", text, re.M)
    assert ids == ["billing-api", "support-bot", "docs-assistant"]


def test_gitignore_rules():
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for needed in (".venv/", ".env", "projects.yaml", "__pycache__/", ".pytest_cache/"):
        assert needed in gi
    assert "state/seen.json" not in gi and "state/" not in gi
