---
name: New provider
about: Request or contribute a new provider adapter (Mistral, DeepSeek, Cohere…)
title: "[provider] <name>"
labels: ["new-provider"]
---

**Provider name**

**Official sources you verified yourself** (exact URLs, opened on: YYYY-MM-DD)
- Deprecations / lifecycle page:
- Changelog / release notes:
- Models API (if any):

**Format of each source** (Markdown twin `.md`, JSON, HTML only, API)

**Where the shutdown / retirement date lives** (table column, API field, narrative text)

**Known limitations** (no dedicated page, "earliest possible" dates, slug re-routes, auth needed…)

**Are you opening a PR?** One file in `src/deprecation_watch/providers/`, one line in `registry.py`,
an offline fixture and a test. See CONTRIBUTING.md. Please do not add sources you did not verify.
