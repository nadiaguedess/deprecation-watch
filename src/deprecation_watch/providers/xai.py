"""xAI (Grok) adapter.

IMPORTANT LIMITATION: xAI has NO dedicated deprecations page. On 2026-12-01 both
``https://docs.grok.com/developers/deprecations`` and its ``.md`` twin returned 404. This adapter
never calls that page.

Sources (checked 2026-12-01):
- https://docs.grok.com/developers/release-notes.md (required): narrative, one section per month.
  Parsed conservatively (deprecated / retired / end of life + backticked slug + date). This is more
  fragile than a table, so if NO dated section can be parsed at all we emit a
  ``source_health_warning`` instead of a false "all clear".
- https://docs.grok.com/llms.txt (required): the index used to DISCOVER migration guides
  (``.../developers/migration/*.md``). The list of guides is never hard-coded: the index is the source.
  Many guides describe a slug REDIRECT (the id keeps resolving but model/price change): that is
  reported as ``rerouted``, not as a hard shutdown.
- GET https://api.x.ai/v1/models (optional, only with XAI_API_KEY): no shutdown_date / lifecycle in
  the official docs or OpenAPI, so it is used for presence/absence only.

Canonical docs host is docs.grok.com (docs.x.ai redirects there).
"""

from __future__ import annotations

import json
import re

from ..collect import CollectContext, FetchResult
from ..models import Finding, Snapshot
from ..textutil import paragraphs, parse_date, sections
from .base import Source, env_value, health_for_failed, merge_findings, narrative_findings

RELEASE_NOTES_URL = "https://docs.grok.com/developers/release-notes.md"
LLMS_TXT_URL = "https://docs.grok.com/llms.txt"
MODELS_URL = "https://api.x.ai/v1/models"
DOCS_HOST = "https://docs.grok.com"

_MIGRATION_LINK = re.compile(r"(https://docs\.grok\.com)?(/developers/migration/[A-Za-z0-9._-]+?)(\.md)?(?=[)\s\]>\"']|$)")
_MONTH_YEAR = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}\b|\b\d{4}-\d{2}(-\d{2})?\b", re.I
)


def migration_urls(llms_txt: str) -> list[str]:
    """Absolute ``.md`` URLs of migration guides listed in llms.txt (docs.grok.com only)."""
    urls: list[str] = []
    for m in _MIGRATION_LINK.finditer(llms_txt or ""):
        url = f"{DOCS_HOST}{m.group(2)}.md"
        if url not in urls:
            urls.append(url)
    return urls


class XAIAdapter:
    name = "xai"
    display_name = "xAI"
    sources = (
        Source("release_notes", RELEASE_NOTES_URL, "markdown", True, (),
               "Release notes (narrative; there is no dedicated deprecations page)"),
        Source("llms_index", LLMS_TXT_URL, "text", True, (),
               "llms.txt index used to discover /developers/migration/*.md guides"),
        Source("migration", f"{DOCS_HOST}/developers/migration/<guide>.md", "markdown", False, (),
               "Migration guides found in llms.txt (dates and slug redirects)"),
        Source("models", MODELS_URL, "json", False, ("XAI_API_KEY",),
               "List models API: presence/absence only (no shutdown field)"),
    )

    def collect(self, ctx: CollectContext) -> dict[str, FetchResult]:
        out = {
            "release_notes": ctx.fetch(RELEASE_NOTES_URL),
            "llms_index": ctx.fetch(LLMS_TXT_URL),
        }
        if out["llms_index"].ok:
            for url in migration_urls(out["llms_index"].text):
                out[f"migration:{url}"] = ctx.fetch(url)
        key = env_value(ctx, ("XAI_API_KEY",))
        if key:
            out["models"] = ctx.fetch(MODELS_URL, {"Authorization": f"Bearer {key}"})
        return out

    def parse(self, payloads: dict[str, FetchResult]) -> Snapshot:
        snap = Snapshot(self.name)
        by_key = {s.key: s for s in self.sources}
        findings: list[Finding] = []

        rn = payloads.get("release_notes")
        if rn is None or not rn.ok:
            snap.health.append(health_for_failed(self.name, by_key["release_notes"], rn))
        else:
            parsed, dated_sections = self.parse_release_notes(rn.text)
            if dated_sections == 0:
                snap.health.append(
                    health_for_failed(
                        self.name, by_key["release_notes"],
                        FetchResult(rn.url, False, rn.status, error="no dated release-note section parsed (layout change?)"),
                    )
                )
            else:
                snap.healthy_sources.add("release_notes")
            findings += parsed

        idx = payloads.get("llms_index")
        if idx is None or not idx.ok:
            snap.health.append(health_for_failed(self.name, by_key["llms_index"], idx))
        elif "docs.grok.com" not in idx.text and "/developers/" not in idx.text:
            snap.health.append(
                health_for_failed(self.name, by_key["llms_index"],
                                  FetchResult(idx.url, False, idx.status, error="llms.txt has no docs links (unexpected body)"))
            )
        else:
            snap.healthy_sources.add("llms_index")

        for key, res in payloads.items():
            if not key.startswith("migration:"):
                continue
            src = Source("migration", res.url, "markdown", False)
            if not res.ok:
                snap.health.append(health_for_failed(self.name, src, res))
                continue
            findings += self.parse_migration_guide(res.text, res.url)
            snap.healthy_sources.add(key)

        models = payloads.get("models")
        if models is not None:
            if models.ok:
                try:
                    data = json.loads(models.text)
                    snap.catalog_ids = {str(m["id"]) for m in data["data"]}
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

    def parse_release_notes(self, md: str) -> tuple[list[Finding], int]:
        out: list[Finding] = []
        dated = 0
        for level in (2, 3):
            for heading, body in sections(md, level):
                if not _MONTH_YEAR.search(heading):
                    continue
                dated += 1
                out += narrative_findings(paragraphs(body), self.name, "release_notes", RELEASE_NOTES_URL,
                                          parse_date(heading))
            if dated:
                break
        return out, dated

    def parse_migration_guide(self, md: str, url: str) -> list[Finding]:
        title = next((ln.lstrip("# ").strip() for ln in md.splitlines() if ln.startswith("# ")), "")
        blocks = paragraphs(md)
        found = narrative_findings(blocks, self.name, "migration_guide", url, None)
        for f in found:
            if title and title not in f.notes:
                f.notes = f"{title}: {f.notes}"
        return found
