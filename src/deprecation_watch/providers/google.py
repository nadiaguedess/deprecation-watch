"""Google Gemini adapter.

Sources (checked 2026-12-01; Markdoc table layout re-checked 2026-12-02):
- https://aistudio.google.com/docs/deprecations.md (required, text/markdown).
  Do NOT use the ai.google.dev ``.md`` twin: it redirects to the AI Studio HTML and loses the Markdown.
  Official tables are Markdoc ``{% table %}`` blocks (bullets + ``---`` row separators). The parser
  also accepts classic pipe Markdown tables (``| ... |``), used by the offline fixtures.
  Columns: release date, shutdown date, recommended replacement. The page itself says dates are the
  EARLIEST possible ones, not necessarily the final date.
  Three special cases are kept apart:
    * "No shutdown date announced" -> no date
    * "N/A"                        -> no date
    * automatic re-route           -> status ``rerouted``: the slug may keep resolving but the
                                      underlying model / price / behavior changes
- https://aistudio.google.com/docs/changelog.md (complementary, on by default).
- GET generativelanguage v1beta/models (optional, GEMINI_API_KEY or GOOGLE_API_KEY): the documented
  ``Model`` object has NO shutdown field, so it is only used for presence/absence of watched ids.
  ``generateContent`` is never called (runtime signal, spends quota).
"""

from __future__ import annotations

import json
import re

from ..collect import CollectContext, FetchResult
from ..models import Finding, Snapshot
from ..textutil import backtick_ids, paragraphs, parse_date, parse_tables, sections, strip_md
from .base import REDIRECT_WORDS, Source, env_value, health_for_failed, merge_findings, narrative_findings

DEPRECATIONS_URL = "https://aistudio.google.com/docs/deprecations.md"
CHANGELOG_URL = "https://aistudio.google.com/docs/changelog.md"
MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"

_NO_SHUTDOWN = re.compile(r"no shutdown date announced", re.I)
_NA = re.compile(r"^\s*(n/?a|-|—|tbd|tba)\s*$", re.I)


class GoogleAdapter:
    name = "google"
    display_name = "Google Gemini"
    sources = (
        Source("deprecations", DEPRECATIONS_URL, "markdown", True, (),
               "Deprecation tables (earliest possible shutdown dates, replacements, re-routes)"),
        Source("changelog", CHANGELOG_URL, "markdown", False, (), "Gemini API changelog (complementary)"),
        Source("models", MODELS_URL, "json", False, ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
               "List models API: presence/absence only (no shutdown field)"),
    )

    def collect(self, ctx: CollectContext) -> dict[str, FetchResult]:
        out = {
            "deprecations": ctx.fetch(DEPRECATIONS_URL),
            "changelog": ctx.fetch(CHANGELOG_URL),
        }
        key = env_value(ctx, ("GEMINI_API_KEY", "GOOGLE_API_KEY"))
        if key:
            out["models"] = ctx.fetch(f"{MODELS_URL}?pageSize=1000", {"x-goog-api-key": key})
        return out

    def parse(self, payloads: dict[str, FetchResult]) -> Snapshot:
        snap = Snapshot(self.name)
        by_key = {s.key: s for s in self.sources}
        findings: list[Finding] = []

        dep = payloads.get("deprecations")
        if dep is None or not dep.ok:
            snap.health.append(health_for_failed(self.name, by_key["deprecations"], dep))
        else:
            rows = self.parse_deprecations_md(dep.text)
            if rows:
                findings += rows
                snap.healthy_sources.add("deprecations")
            else:
                snap.health.append(
                    health_for_failed(
                        self.name, by_key["deprecations"],
                        FetchResult(dep.url, False, dep.status, error="no deprecation table rows parsed (layout change?)"),
                    )
                )

        ch = payloads.get("changelog")
        if ch is not None:
            if ch.ok:
                findings += self.parse_changelog(ch.text)
                snap.healthy_sources.add("changelog")
            else:
                snap.health.append(health_for_failed(self.name, by_key["changelog"], ch))

        models = payloads.get("models")
        if models is not None:
            if models.ok:
                try:
                    data = json.loads(models.text)
                    items = data["models"]
                    snap.catalog_ids = {str(m["name"]).removeprefix("models/") for m in items}
                    snap.healthy_sources.add("models")
                except (ValueError, TypeError, KeyError) as exc:
                    snap.health.append(
                        health_for_failed(self.name, by_key["models"],
                                          FetchResult(models.url, False, models.status, error=f"unexpected body: {exc}"))
                    )
            else:
                snap.health.append(health_for_failed(self.name, by_key["models"], models))

        snap.findings = merge_findings(findings)
        return snap

    def parse_deprecations_md(self, md: str) -> list[Finding]:
        out: list[Finding] = []
        for t in parse_tables(md):
            model_col = t.column("model", "agent", exclude=("replacement",))
            shut_col = t.column("shutdown", "deprecation date", "discontinu")
            if not model_col or not shut_col:
                continue
            kind = "feature" if "agent" in model_col.lower() else "model"
            repl_col = t.column("replacement")
            for row in t.rows:
                ids = backtick_ids(row.get(model_col, "")) or (
                    [strip_md(row[model_col])] if strip_md(row.get(model_col, "")) else []
                )
                if not ids:
                    continue
                shut_cell = row.get(shut_col, "")
                repl_cell = row.get(repl_col, "") if repl_col else ""
                row_text = " ".join(row.values())
                notes: list[str] = []
                shutdown = None
                status = "deprecated"
                if _NO_SHUTDOWN.search(shut_cell):
                    notes.append("no shutdown date announced")
                elif _NA.match(strip_md(shut_cell)):
                    notes.append("shutdown date: N/A")
                else:
                    shutdown = parse_date(shut_cell)
                    if shutdown:
                        notes.append("earliest possible date (the source says the final date may be later)")
                replacement = None
                redirect = REDIRECT_WORDS.search(row_text)
                if redirect:
                    status = "rerouted"
                    after = [i for i in backtick_ids(row_text[redirect.end():]) if i not in ids]
                    replacement = after[0] if after else None
                    notes.append(
                        "automatic re-route: the slug may keep resolving, but model/price/behavior change"
                    )
                if not replacement:
                    r = [i for i in backtick_ids(repl_cell) if i not in ids]
                    replacement = r[0] if r else (strip_md(repl_cell) or None)
                    if replacement and _NA.match(replacement):
                        replacement = None
                out.append(
                    Finding(
                        provider=self.name, kind=kind, id=ids[0], aliases=ids[1:], status=status,
                        shutdown_date=shutdown,
                        replacement=replacement, notes="; ".join(notes), source="deprecations",
                        source_url=DEPRECATIONS_URL,
                    )
                )
        return out

    def parse_changelog(self, md: str) -> list[Finding]:
        out: list[Finding] = []
        for heading, body in sections(md, 2) or [("", md)]:
            out += narrative_findings(paragraphs(body), self.name, "changelog", CHANGELOG_URL, parse_date(heading))
        return out
