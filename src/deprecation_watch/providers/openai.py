"""OpenAI adapter.

Sources (checked 2026-12-01):
- deprecations.md (required, text/markdown): upcoming / feature-endpoint / past tables.
- openai-openapi openapi.json (required): operations flagged ``deprecated: true``.
  A route may simply disappear from the spec after shutdown; we never invent it.
- changelog.md (complementary, on by default). There is no official RSS feed.
- GET /v1/models (optional, only with OPENAI_API_KEY): official ``shutdown_date`` per model.
  Covers models only, not endpoints. Presence does not prove the model still serves requests.

Not used on purpose: ``Deprecation``/``Sunset`` response headers and GitHub Releases of the spec.
"""

from __future__ import annotations

import json

from ..collect import CollectContext, FetchResult
from ..models import Finding, Snapshot
from ..textutil import backtick_ids, paragraphs, parse_date, parse_tables, sections, strip_md
from .base import Source, env_value, health_for_failed, merge_findings, narrative_findings

DEPRECATIONS_URL = "https://developers.openai.com/api/docs/deprecations.md"
OPENAPI_URL = "https://raw.githubusercontent.com/openai/openai-openapi/main/openapi.json"
CHANGELOG_URL = "https://developers.openai.com/api/docs/changelog.md"
MODELS_URL = "https://api.openai.com/v1/models"

HTTP_METHODS = ("get", "post", "put", "patch", "delete")


class OpenAIAdapter:
    name = "openai"
    display_name = "OpenAI"
    sources = (
        Source("deprecations", DEPRECATIONS_URL, "markdown", True, (), "Deprecation tables (models, features, endpoints)"),
        Source("openapi", OPENAPI_URL, "json", True, (), "Official OpenAPI spec, operations with deprecated: true"),
        Source("changelog", CHANGELOG_URL, "markdown", False, (), "API changelog (complementary, no RSS)"),
        Source("models", MODELS_URL, "json", False, ("OPENAI_API_KEY",), "List models API: shutdown_date per model"),
    )

    def collect(self, ctx: CollectContext) -> dict[str, FetchResult]:
        out: dict[str, FetchResult] = {}
        for src in self.sources:
            if src.needs_env:
                key = env_value(ctx, src.needs_env)
                if not key:
                    continue
                out[src.key] = ctx.fetch(src.url, {"Authorization": f"Bearer {key}"})
            else:
                out[src.key] = ctx.fetch(src.url)
        return out

    # ------------------------------------------------------------------ parse
    def parse(self, payloads: dict[str, FetchResult]) -> Snapshot:
        snap = Snapshot(self.name)
        findings: list[Finding] = []
        by_key = {s.key: s for s in self.sources}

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

        spec = payloads.get("openapi")
        if spec is None or not spec.ok:
            snap.health.append(health_for_failed(self.name, by_key["openapi"], spec))
        else:
            try:
                findings += self.parse_openapi(json.loads(spec.text))
                snap.healthy_sources.add("openapi")
            except (ValueError, TypeError, AttributeError) as exc:
                snap.health.append(
                    health_for_failed(self.name, by_key["openapi"],
                                      FetchResult(spec.url, False, spec.status, error=f"unexpected body: {exc}"))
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
                    catalog, extra = self.parse_models(json.loads(models.text))
                    snap.catalog_ids = catalog
                    findings += extra
                    snap.healthy_sources.add("models")
                except (ValueError, TypeError, AttributeError) as exc:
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
        for table in parse_tables(md):
            item_col = table.column(
                "model", "system", "feature", "endpoint", "deprecated", "legacy", exclude=("replacement", "price")
            )
            date_col = table.column("shutdown") or table.column("date")
            repl_col = table.column("replacement")
            if not item_col or not date_col:
                continue
            heading = table.heading.lower()
            past = "past" in heading or "previous" in heading or "completed" in heading
            feature_table = "feature" in heading or "endpoint" in heading or "feature" in item_col.lower()
            notice = parse_date(table.heading)
            for row in table.rows:
                cell = row.get(item_col, "")
                ids = backtick_ids(cell) or ([strip_md(cell)] if strip_md(cell) else [])
                if not ids:
                    continue
                main, aliases = ids[0], ids[1:]
                if main.startswith("/"):
                    kind = "endpoint"
                elif feature_table:
                    kind = "feature"
                else:
                    kind = "model"
                repl_cell = row.get(repl_col, "") if repl_col else ""
                repl_ids = backtick_ids(repl_cell)
                replacement = repl_ids[0] if repl_ids else (strip_md(repl_cell) or None)
                out.append(
                    Finding(
                        provider=self.name,
                        kind=kind,
                        id=main,
                        aliases=aliases,
                        status="shutdown" if past else "deprecated",
                        shutdown_date=parse_date(row.get(date_col, "")),
                        notice_date=notice,
                        replacement=replacement if replacement not in ("", "-", "—", "N/A") else None,
                        notes="",
                        source="deprecations",
                        source_url=DEPRECATIONS_URL,
                    )
                )
        return out

    def parse_openapi(self, spec: dict) -> list[Finding]:
        paths = spec["paths"]
        if not isinstance(paths, dict) or not paths:
            raise ValueError("openapi without paths")
        out: list[Finding] = []
        for path, ops in paths.items():
            if not isinstance(ops, dict):
                continue
            for method in HTTP_METHODS:
                op = ops.get(method)
                if not isinstance(op, dict) or op.get("deprecated") is not True:
                    continue
                full = "/v1" + path if not path.startswith("/v1") else path
                desc = f"{op.get('summary', '')} {op.get('description', '')}".strip()
                out.append(
                    Finding(
                        provider=self.name,
                        kind="endpoint",
                        id=full,
                        aliases=[path, f"{method.upper()} {full}"],
                        status="deprecated",
                        shutdown_date=parse_date(desc),
                        notes=(op.get("summary") or "").strip(),
                        source="openapi",
                        source_url=OPENAPI_URL,
                    )
                )
        return merge_findings(out)

    def parse_changelog(self, md: str) -> list[Finding]:
        out: list[Finding] = []
        secs = sections(md, 2) or [("", md)]
        for heading, body in secs:
            out += narrative_findings(paragraphs(body), self.name, "changelog", CHANGELOG_URL, parse_date(heading))
        return out

    def parse_models(self, data: dict) -> tuple[set[str], list[Finding]]:
        items = data["data"]
        if not isinstance(items, list):
            raise ValueError("models.data is not a list")
        ids: set[str] = set()
        extra: list[Finding] = []
        for m in items:
            mid = m["id"]
            ids.add(mid)
            sd = m.get("shutdown_date")
            if sd:
                extra.append(
                    Finding(
                        provider=self.name, kind="model", id=mid, status="deprecated",
                        shutdown_date=parse_date(str(sd)), notes="shutdown_date from List models API",
                        source="models", source_url=MODELS_URL,
                    )
                )
        return ids, extra
