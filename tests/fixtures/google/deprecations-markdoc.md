<!-- Test fixture for deprecation-watch: Markdoc {% table %} layout as published by
     https://aistudio.google.com/docs/deprecations.md (checked 2026-12-02).
     Rows and dates are illustrative, in the official block structure. -->
# Gemini deprecations

This page lists the known deprecation schedules for stable (GA) and preview models
and for managed agents in the Gemini API.

{% callout type="note" %}
Note: The shutdown dates listed in the table indicate the earliest possible
dates on which a model might be retired.

{% /callout %}

## Gemini 4 models {% id="gemini-4-models" %}

{% table %}

- Model
- Release date
- Shutdown date
- Recommended replacement

---

- `gemini-4-neon`
- November 18, 2026
- No shutdown date announced

---

- `gemini-4-hydrogen`
- November 12, 2026
- No shutdown date announced

{% /table %}

## Gemini 3 models {% id="gemini-3-models" %}

{% table %}

- Model
- Release date
- Shutdown date
- Recommended replacement

---

- `gemini-3.8-flash`
- September 2, 2026
- No shutdown date announced

---

- `gemini-3.7-flash`
- August 13, 2026
- N/A
- `gemini-3.8-flash` (`gemini-3.7-flash` is no longer available in Google AI Studio; the endpoint is not shutting down and automatically routes API requests to `gemini-3.8-flash`)

---

- `gemini-3.1-flash-lite`
- May 7, 2026
- May 7, 2027
- `gemini-3.5-flash-lite`
{% /table %}

### Preview models {% id="gemini-3-preview-models" %}

{% table %}

- Model
- Release date
- Shutdown date
- Recommended replacement

---

- `gemini-3.1-flash-tts-preview`
- February 26, 2026
- December 18, 2026
- `gemini-3.8-flash-tts` or `gemini-3.8-flash-lite-tts`

---

- `gemini-3.1-pro-preview`
- February 19, 2026
- No shutdown date announced

{% /table %}

## Managed agents {% id="managed-agents" %}

### Deprecated agents {% id="managed-agents-deprecated-agents" %}

{% table %}

- Agent
- Release date
- Shutdown date
- Recommended replacement

---

- `deep-research-pro-preview-12-2025`
- December 11, 2025
- October 23, 2026
- `deep-research-preview-04-2026`
{% /table %}
