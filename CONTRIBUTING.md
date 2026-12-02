# Contributing

Thanks for helping! The most valuable contribution is a new **provider adapter** or a fix for a
parser after an official page changed its layout.

## Golden rule

**Never add a source you did not verify yourself.** No guessed URLs, no invented RSS feeds, no
"there is probably a deprecations page". If a provider has no dedicated page (like xAI today), say
so in the docstring, in `docs/SOURCES.md` and in the README.

## Add a provider in 5 steps

The core never changes. A provider is one file.

1. **Adapter**: create `src/deprecation_watch/providers/<id>.py` with a class that has:
   - `name` (the id used in `projects.yaml`), `display_name`, `sources` (tuple of `Source`);
   - `collect(ctx) -> dict[str, FetchResult]`: network only, through `ctx.fetch(url, headers)`;
   - `parse(payloads) -> Snapshot`: pure function returning canonical `Finding`s
     (`provider`, `kind`, `id`, `aliases`, `status`, `shutdown_date`, `notice_date`, `replacement`,
     `notes`, `source`, `source_url`) and `HealthWarning`s.
   Prefer the official Markdown twin (`.md`) over HTML. Optional catalog APIs must only run when
   their env var is set.
2. **Register** it: one line in `src/deprecation_watch/providers/registry.py`.
3. **Fixture**: save a short, realistic excerpt of each official source in
   `tests/fixtures/<id>/` (no secrets, no personal data).
4. **Test**: `tests/test_parse_<id>.py` covering dates, replacement, status, the "no date" cases,
   and the broken/empty layout case (it must produce a `source_health_warning`, not a crash and not
   an "all clear").
5. **Docs**: a row in `docs/SOURCES.md` and in both READMEs (`README.md`, `README.pt-BR.md`).

## Health rules every adapter must follow

- 404 / 5xx / timeout / empty or unexpected body -> `HealthWarning`.
- A source that normally has a table but parses to 0 rows -> `HealthWarning`.
- Never treat a sick source as "the model disappeared".
- `watched_item_missing` is only computed from a healthy catalog API response.

## Running the tests

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

The suite is 100% offline (fixtures + `httpx.MockTransport`). Tests that would hit the real internet
must be marked `@pytest.mark.network`; they are skipped by default.

GitHub Actions runs the same command on every push and pull request, on Python 3.11 and 3.12
(see [`.github/workflows/tests.yml`](.github/workflows/tests.yml)). The daily monitor job
([`deprecation-watch.yml`](.github/workflows/deprecation-watch.yml)) is separate: it is not the test
suite.

## Style

Deterministic code only. No LLM calls, no official AI SDKs, no HTML scraping libraries. Runtime
dependencies are `httpx` and `pyyaml`.
