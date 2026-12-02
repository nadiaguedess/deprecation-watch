# Official sources (v1)

Last manual check: **2026-12-01**. Only these URLs are used. Markdown twins (`.md`) are preferred
over HTML whenever they exist.

| Provider | Source | URL | Expected `Content-Type` | Covers | Required |
|---|---|---|---|---|---|
| OpenAI | deprecations | `https://developers.openai.com/api/docs/deprecations.md` | `text/markdown` | Upcoming, feature/endpoint and past shutdown tables | yes |
| OpenAI | openapi | `https://raw.githubusercontent.com/openai/openai-openapi/main/openapi.json` | `application/json` / `text/plain` | Operations with `deprecated: true` | yes |
| OpenAI | changelog | `https://developers.openai.com/api/docs/changelog.md` | `text/markdown` | Narrative announcements (complementary) | on by default |
| OpenAI | models API | `https://api.openai.com/v1/models` | `application/json` | `shutdown_date` per model | only with `OPENAI_API_KEY` |
| Anthropic | model deprecations | `https://platform.claude.com/docs/en/about-claude/model-deprecations.md` | `text/markdown` | Model status, deprecation and tentative retirement dates, replacements, API parameter deprecations | yes |
| Anthropic | models API | `https://api.anthropic.com/v1/models` | `application/json` | `lifecycle`, `deprecated_at`, `retires_at` | only with `ANTHROPIC_API_KEY` |
| Google Gemini | deprecations | `https://aistudio.google.com/docs/deprecations.md` | `text/markdown` | Release date, shutdown date, recommended replacement | yes |
| Google Gemini | changelog | `https://aistudio.google.com/docs/changelog.md` | `text/markdown` | Narrative announcements (complementary) | on by default |
| Google Gemini | models API | `https://generativelanguage.googleapis.com/v1beta/models` | `application/json` | Presence/absence only | only with `GEMINI_API_KEY` or `GOOGLE_API_KEY` |
| xAI | release notes | `https://docs.grok.com/developers/release-notes.md` | `text/markdown` | Narrative, one section per month | yes |
| xAI | llms.txt index | `https://docs.grok.com/llms.txt` | `text/plain` | Discovery of `/developers/migration/*.md` guides | yes |
| xAI | migration guides | `https://docs.grok.com/developers/migration/<guide>.md` (from llms.txt) | `text/markdown` | Retirement dates and slug redirects | discovered |
| xAI | models API | `https://api.x.ai/v1/models` | `application/json` | Presence/absence only | only with `XAI_API_KEY` |

## Limitations and rules

- **OpenAI**: the List models API covers models, not endpoints. Being listed does not prove a model
  still serves requests, and a listed `shutdown_date` may already be in the past. A deprecated route
  may simply disappear from the OpenAPI spec after shutdown; we never assume it is still there.
  There is no official RSS feed for the changelog. `Deprecation`/`Sunset` response headers and
  GitHub Releases of the spec are not used.
- **Anthropic**: "Not sooner than <date>" is a minimum commitment, **not** a shutdown date, so it
  never opens a window. "To be announced" and "N/A" mean no date. Dates apply to the Claude API
  and Anthropic-operated platforms. Calendars of cloud partners (for example Bedrock or
  Google-managed offerings) are out of scope in v1. The old docs host redirects, so the adapter
  calls the canonical host. On the models API, a past `retires_at` on a `deprecated` model means a
  delayed retirement; only `lifecycle: retired` means retired. Retired models are only listed when
  explicitly requested, and v1 does not request them. Requests send the `anthropic-version` value
  shown in the official List Models docs (`2023-06-01`) and authenticate with the documented
  `x-api-key` header.
- **Google Gemini**: the page says the dates are the **earliest possible** shutdown dates, not
  necessarily the final ones. The parser keeps three cases apart:
  - "No shutdown date announced";
  - "N/A";
  - automatic **re-route**, where the slug keeps resolving but model, price or behavior changes.
    These rows are reported as `rerouted`.

  The `ai.google.dev` Markdown twin redirects to HTML, so the adapter reads
  `aistudio.google.com`. The documented `Model` object has **no** shutdown field.
  `generateContent` is never called, because it spends quota.
- **xAI**: there is **no dedicated deprecations page**.
  `https://docs.grok.com/developers/deprecations` and its `.md` returned **404** on 2026-12-01.
  The release notes are narrative and fragile; when no dated section can be parsed, the adapter
  emits a `source_health_warning` instead of an "all clear". Migration guides are discovered
  through `llms.txt` and are never hard-coded. Many guides describe a slug **redirect**; these are
  reported as `rerouted`, not as a hard shutdown. The official API docs and OpenAPI have no
  `shutdown_date` or `lifecycle`. `docs.x.ai` redirects to `docs.grok.com`.

## Health

Any 404, 5xx, timeout, empty or unexpected body, or a table source parsed to zero rows, produces a
`source_health_warning`. When that happens:

- the other providers still run;
- nothing from the sick source is treated as removed;
- the last good state is kept;
- the CLI exits with code `20`.
