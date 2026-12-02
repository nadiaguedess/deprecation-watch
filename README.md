# deprecation-watch

🇧🇷 [Leia em Português (README.pt-BR.md)](README.pt-BR.md)

**A deterministic daily monitor of LLM provider deprecations.** It reads the official
deprecation sources of OpenAI, Anthropic (Claude), Google Gemini and xAI (Grok), matches them
against a map of your projects, and tells you **which project breaks and in how many days**.
It uses no LLM and spends no tokens.

## Quick start: Fork → edit `projects.yaml` → enable Actions (about 1 minute)

1. **Fork** this repository.
2. Create a `projects.yaml` in your fork. Copy `projects.example.yaml` and list what each project
   calls:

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
secret. The workflow commits only `state/seen.json`, which prevents duplicate alerts.

## What an alert looks like

```
deprecation-watch · window_entered

OpenAI model `gpt-4.1-mini` shuts down on 2027-01-14 (44 days).
Recommended replacement: `gpt-6-luna`.
Source: https://developers.openai.com/api/docs/deprecations.md

Projects at risk:
- Billing API (`billing-api`) — breaks in 44 days
- Docs assistant (`docs-assistant`) — breaks in 44 days
```

**Event types:**

- `new_deprecation`;
- `window_entered`: once per window (60/30/14/7 days by default);
- `shutdown_date_changed`;
- `overdue`: the shutdown date has passed;
- `watched_item_missing`: only raised from a healthy official catalog;
- `source_health_warning`.

If a model is used by two projects, you get **one** alert that lists both. Projects that don't use
the item are never mentioned.

**Severity:**

| Severity | When |
|---|---|
| critical | overdue, 7 days or less, or item missing |
| warning | 30 days or less |
| info | 60-day window, or deprecated with no date yet |

**CLI exit codes:**

| Code | Meaning |
|---|---|
| `0` | nothing new |
| `10` | there are alerts |
| `20` | an official source is unhealthy (fails the job) |

## Providers and official sources

| Provider | Official sources | Notes |
|---|---|---|
| OpenAI | `deprecations.md`, OpenAPI spec (`deprecated: true`), `changelog.md`, optional `/v1/models` | `/v1/models` exposes `shutdown_date`, for models only |
| Anthropic | `model-deprecations.md`, optional `/v1/models` | "Not sooner than" is **not** a shutdown date |
| Google Gemini | AI Studio `deprecations.md` + `changelog.md`, optional models list | Dates are the *earliest possible*. Automatic re-routes are reported as `rerouted` (the slug keeps resolving, but model/price/behavior change) |
| xAI | `release-notes.md`, `llms.txt` → migration guides, optional `/v1/models` | **xAI has no dedicated deprecations page** (it returned 404 on 2026-12-01), so parsing is conservative and any layout break raises a health warning |

See [docs/SOURCES.md](docs/SOURCES.md) for the exact URLs and limitations.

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

## Run locally or on a server (EC2, VPS)

The default path for the community is GitHub Actions, which needs no server. To run it on your
own machine or server instead:

```bash
python -m venv .venv
source .venv/bin/activate   # on Windows: .venv\Scripts\activate
pip install -e .
cp projects.example.yaml projects.yaml
deprecation-watch validate --config projects.yaml
deprecation-watch check --config projects.yaml --dry-run
```

**Other commands:**

```bash
deprecation-watch providers                      # adapters and the sources each one uses
deprecation-watch check --as-of 2026-12-01 --format json --dry-run
```

`--dry-run` only prints the report. It opens no issue, calls no webhook and writes no state.

**cron** (every day at 11:00):

```cron
0 11 * * * cd /opt/deprecation-watch && .venv/bin/deprecation-watch check --config projects.yaml >> watch.log 2>&1
```

**systemd timer:**

```ini
# /etc/systemd/system/deprecation-watch.service
[Service]
Type=oneshot
WorkingDirectory=/opt/deprecation-watch
EnvironmentFile=-/opt/deprecation-watch/.env
ExecStart=/opt/deprecation-watch/.venv/bin/deprecation-watch check --config projects.yaml
SuccessExitStatus=10

# /etc/systemd/system/deprecation-watch.timer
[Timer]
OnCalendar=*-*-* 11:00:00
Persistent=true
[Install]
WantedBy=timers.target
```

## Contributing a new provider

A new provider is one file, one registry line, one offline fixture and one test. The core does not
change. See [CONTRIBUTING.md](CONTRIBUTING.md). Please never add a source you have not verified.

## License

[MIT](LICENSE)
