![deprecation-watch](assets/banner.png)

# deprecation-watch

🇧🇷 [Leia em Português (README.pt-BR.md)](README.pt-BR.md)

[![Daily check](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/deprecation-watch.yml/badge.svg)](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/deprecation-watch.yml) [![Tests](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/tests.yml/badge.svg)](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/tests.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab) ![4 providers](https://img.shields.io/badge/providers-4-2ea44f) ![Zero LLM](https://img.shields.io/badge/runtime-zero%20LLM%20%C2%B7%20zero%20tokens-5b5bd6) ![EN + PT-BR](https://img.shields.io/badge/docs-EN%20%2B%20PT--BR-0f766e) ![License: MIT](https://img.shields.io/badge/License-MIT-yellow)

A **daily, deterministic monitor of LLM provider deprecations.** It reads the official deprecation
sources of OpenAI, Anthropic (Claude), Google Gemini and xAI (Grok), matches them against a map of
your projects, and tells you **which project breaks and in how many days**.

It uses no LLM and spends no tokens. The only runtime dependencies are `httpx` and `pyyaml`.

**Who it's for:** anyone who ships software on top of LLM APIs and does not want to find out about a
model shutdown when production breaks.

**On day one you can:** fork the repo, list what each of your projects calls in `projects.yaml`,
enable GitHub Actions, and get a GitHub Issue the moment something you use is deprecated.

---

## Quick start: Fork → edit `projects.yaml` → enable Actions (about 1 minute)

1. **Fork** this repository.
2. Create a `projects.yaml` in your fork. Copy [`projects.example.yaml`](projects.example.yaml) and
   list what each project calls:

   ```yaml
   window_days: [60, 30, 14, 7]
   projects:
     - id: billing-api
       name: Billing API
       owner: platform-team
       providers:
         openai:
           models: [gpt-4.1-mini]
           endpoints: [/v1/responses]
         anthropic:
           models: [claude-sonnet-4-6]
     - id: support-bot
       name: Support bot
       providers:
         anthropic:
           models: [claude-haiku-4-5-20251001]
   ```

   `projects.yaml` is git-ignored in this upstream repo, so nobody's real map lands here. In
   **your fork**, run `git add -f projects.yaml` to commit it so the workflow can use it. If no
   `projects.yaml` exists, the workflow falls back to `projects.example.yaml`.
3. Open the **Actions** tab of your fork and enable workflows. The job runs every day at
   11:00 UTC. You can also start it by hand with **Run workflow**, optionally as a dry run.

Alerts arrive as **GitHub Issues** in your fork, using the built-in `GITHUB_TOKEN` with no extra
secret. The workflow ([`deprecation-watch.yml`](.github/workflows/deprecation-watch.yml)) commits
only `state/seen.json`, which prevents duplicate alerts.

---

## What an alert looks like

Real output of `deprecation-watch check --config projects.example.yaml --dry-run`, captured on
2026-12-02 against the live official pages:

```
deprecation-watch · new_deprecation

Google Gemini model `gemini-3.1-flash-lite` shuts down on 2027-05-07 (156 days).
Recommended replacement: `gemini-3.5-flash-lite`.
Note: earliest possible date (the source says the final date may be later).
Source: https://aistudio.google.com/docs/deprecations.md

Projects at risk:
- Billing API (`billing-api`) — breaks in 156 days
- Docs assistant (`docs-assistant`) — breaks in 156 days
```

When the daily job is not a dry run, that same event is opened as a GitHub Issue:

**Title:**

```
[deprecation-watch] Google Gemini `gemini-3.1-flash-lite` shuts down in 156 days
```

**Labels:** `deprecation-watch` · `provider:google` · `severity:info` · `project:billing-api` · `project:docs-assistant`

| Project | Owner | Days left | Replacement | Official source |
|---|---|---|---|---|
| Billing API (`billing-api`) | platform-team | 156 | `gemini-3.5-flash-lite` | https://aistudio.google.com/docs/deprecations.md |
| Docs assistant (`docs-assistant`) | — | 156 | `gemini-3.5-flash-lite` | https://aistudio.google.com/docs/deprecations.md |

_Opened by deprecation-watch (deterministic, no LLM)._

The title, labels, project table and footer line follow the real Issue notifier. `severity:info`
is correct here: 156 days is still outside the 30-day warning window. The hidden HTML markers used
for dedupe are omitted from this preview.

**Event types:** `new_deprecation` · `window_entered` (once per window: 60/30/14/7 days by default)
· `shutdown_date_changed` · `overdue` (the shutdown date has passed) · `watched_item_missing` (only
from a healthy official catalog) · `source_health_warning`.

If a model is used by two projects, you get **one** alert that lists both. Projects that don't use
the item are never mentioned.

**Severity:**

| Severity | When |
|---|---|
| critical | overdue, 7 days or less, or item missing |
| warning | 30 days or less |
| info | 60-day window, a newer deprecation, or deprecated with no date yet |

**CLI exit codes:**

| Code | Meaning |
|---|---|
| `0` | nothing new |
| `10` | there are alerts |
| `20` | an official source is unhealthy (fails the job) |

---

## How it's organized

The daily path is a short pipeline: official pages are parsed, findings are matched to your
`projects.yaml`, already-seen alerts are skipped, and one GitHub Issue is opened (an optional
webhook can fire too).

```mermaid
flowchart LR
  A[Official sources] --> B[Adapters]
  B --> C[Findings]
  D[projects.yaml] --> E[Engine]
  C --> E
  F[state/seen.json] --> E
  E --> G[GitHub Issue]
  E --> H[Optional webhook]
```

```
src/deprecation_watch/
  providers/   one adapter per provider: openai, anthropic, google, xai (+ registry)
  notifiers/   github_issue, webhook, console
  engine.py    matches findings with projects.yaml, dedupes, builds the events
  state.py     state/seen.json (what was already alerted)
tests/         offline suite: fixtures + mocked HTTP, no real network
docs/SOURCES.md   exact official URLs and known limitations
docs/self-host.md   cron and systemd, if you run it on your own server
.github/workflows/deprecation-watch.yml   the daily job
.github/workflows/tests.yml               pytest on every push and PR (Python 3.11 and 3.12)
projects.example.yaml   copy it to projects.yaml
```

The tool was built to grow: each provider is a single file. See
[Contributing a new provider](#contributing-a-new-provider).

---

## Providers and official sources

| Provider | Official sources | Notes |
|---|---|---|
| OpenAI | `deprecations.md`, OpenAPI spec (`deprecated: true`), `changelog.md`, optional `/v1/models` | `/v1/models` exposes `shutdown_date`, for models only |
| Anthropic | `model-deprecations.md`, optional `/v1/models` | "Not sooner than" is **not** a shutdown date |
| Google Gemini | AI Studio `deprecations.md` + `changelog.md`, optional models list | Dates are the *earliest possible*. Automatic re-routes are reported as `rerouted` (the slug keeps resolving, but model/price/behavior change) |
| xAI | `release-notes.md`, `llms.txt` → migration guides, optional `/v1/models` | **xAI has no dedicated deprecations page** (it returned 404 on 2026-12-01), so parsing is conservative and any layout break raises a health warning |

See [docs/SOURCES.md](docs/SOURCES.md) for the exact URLs and limitations.

---

## Optional configuration

All of these are optional. Add them as **repository secrets** in your fork, or as environment
variables when you run locally. Without them, the job reads only the public pages.

| Variable | Effect |
|---|---|
| `OPENAI_API_KEY` | reads `/v1/models` (`shutdown_date`, presence) |
| `ANTHROPIC_API_KEY` | reads `/v1/models` (`lifecycle`, `retires_at`) |
| `GEMINI_API_KEY` or `GOOGLE_API_KEY` | reads the models list (presence only) |
| `XAI_API_KEY` | reads `/v1/models` (presence only) |
| `WEBHOOK_URL` (alias `ALERT_WEBHOOK_URL`) | POSTs a JSON payload. Discord and Slack URLs are detected automatically; `WEBHOOK_PRESET=generic\|discord\|slack\|n8n` forces a format. n8n and WhatsApp bridges receive the clean JSON |
| `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` | sends the alert text to Telegram |

The webhook and Telegram channels need `alerts.webhook: true` in `projects.yaml`.
See [`.env.example`](.env.example) for local runs.

---

## Run locally

The default path for the community is GitHub Actions, which needs no server. To run it on your
own machine (Python 3.11+):

```bash
python -m venv .venv
source .venv/bin/activate   # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp projects.example.yaml projects.yaml
deprecation-watch validate --config projects.yaml
deprecation-watch check --config projects.yaml --dry-run
pytest -q
```

**Other commands:**

```bash
deprecation-watch providers                      # adapters and the sources each one uses
deprecation-watch check --as-of 2026-12-01 --format json --dry-run
```

`--dry-run` only prints the report. It opens no issue, calls no webhook and writes no state.

To run it every day on a server (cron or systemd), see [docs/self-host.md](docs/self-host.md).

---

## Contributing a new provider

A new provider is one file, one registry line, one offline fixture and one test. The core does not
change. See [CONTRIBUTING.md](CONTRIBUTING.md). Please never add a source you have not verified.

House rules: no secrets, no personal data, no local paths, and the test suite stays 100% offline
(`pytest`). GitHub Actions runs the same suite on Python 3.11 and 3.12.

---

## Tried it? Tell us

- ⭐ **Leave a Star** if it saved you from a surprise shutdown. It helps more people find the repo.
- 🧩 **Request or contribute a provider** (Mistral, DeepSeek, Cohere…) with a
  [new-provider issue](https://github.com/nadiaguedess/deprecation-watch/issues/new?template=new-provider.md).
- 🛠️ **Official doc changed its layout?** Open a
  [parser-broken issue](https://github.com/nadiaguedess/deprecation-watch/issues/new?template=parser-broken.md).

---

## License and credits

[MIT](LICENSE). Use, adapt and redistribute.

Independent project: not affiliated with, endorsed by or sponsored by OpenAI, Anthropic, Google or xAI.

---

<sub>Made by Nádia · [X](https://x.com/nadiagueds) · [Instagram](https://www.instagram.com/nadiaguedess/)</sub>
