<!-- Test fixture for deprecation-watch: shortened excerpt that mimics the layout of the official page. Rows and dates are illustrative. -->
# Model deprecations

As we launch safer and more capable models, we regularly retire older models.

## Model status

| API Model Name | Current State | Deprecated | Tentative Retirement Date |
|:---|:---|:---|:---|
| `claude-3-haiku-20240307` | Retired | October 7, 2025 | January 5, 2026 |
| `claude-opus-4-20250514` | Deprecated | October 28, 2026 | To be announced |
| `claude-sonnet-4-5-20250929` | Deprecated | November 3, 2026 | March 3, 2027 |
| `claude-haiku-4-5-20251001` | Active | N/A | Not sooner than October 15, 2026 |
| `claude-sonnet-4-6` | Active | N/A | Not sooner than February 17, 2027 |
| `claude-3-5-haiku-20241022` | Legacy | N/A | N/A |

## Deprecation history

### 2026-11-03: Claude Sonnet 4.5

| Retirement Date | Deprecated Model | Recommended Replacement |
|:---|:---|:---|
| March 3, 2027 | `claude-sonnet-4-5-20250929` | `claude-sonnet-4-6` |

### 2026-10-28: Claude Opus 4

| Retirement Date | Deprecated Model | Recommended Replacement |
|:---|:---|:---|
| To be announced | `claude-opus-4-20250514` | `claude-opus-4-5` |

## API parameter deprecations

| Parameter | Status | Deprecated | Removal date | Replacement |
|:---|:---|:---|:---|:---|
| `max_tokens_to_sample` | Removed | 2024-09-01 | 2025-02-01 | `max_tokens` |
| `thinking.budget_tokens` | Deprecated | 2026-09-01 | Not sooner than March 1, 2027 | `thinking.effort` |
