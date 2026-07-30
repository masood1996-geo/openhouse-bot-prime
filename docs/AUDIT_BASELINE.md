# Audit baseline

Recorded on 2026-07-30 before repair work.

## Repository

- Canonical source: `masood1996-geo/openhouse-bot`
- Source branch: `main`
- Source commit: `71f4ef2`
- Repair branch: `agent/audit-repair-openhouse-prime`
- Pre-existing dirty files: none in the canonical checkout or either supplied
  nested checkout
- Python available to the shell: 3.13.14
- Locked project interpreter selected by uv: 3.11.15
- Package manager: uv 0.11.3 with `uv.lock`
- Test framework: pytest/unittest
- Linter: Pylint
- Type checker: Pyright
- CI: separate tests, lint/security, and type workflows
- Canonical license: GNU AGPL-3.0 from `LICENSE` and GitHub metadata
- README badge before repair: MIT

## Initial verification

| Command | Initial result |
| --- | --- |
| `uv sync --frozen` | Passed |
| existing CI-equivalent pytest command | Failed collection: `requests_mock` and `mockfirestore` were not installed |
| `pylint openhouse` without `--exit-zero` | Failed; legacy findings and an obsolete `.pylintrc` option |
| `pyright --verifytypes openhouse` without `|| true` | Failed; package had no `py.typed` marker and reported 0% completeness |

Every original workflow suppressed its primary failure with `|| true` or
`--exit-zero`, so a green workflow was not a quality-gate result.

## Issue classification

| ID | Status at baseline | Root cause | Severity |
| --- | --- | --- | --- |
| OH-01 | Confirmed | MIT badge conflicted with AGPL license | High |
| OH-02 | Confirmed | worldwide, count, bypass, and uptime claims were not traceable | High |
| OH-03 | Confirmed | sequential pipeline and process-local events; no durable state model | Medium |
| OH-04 | Confirmed | smart-crawler-only failure counter; runner kept retrying | High |
| OH-05 | Partially fixed | enum and manual catches existed; no central classifier | High |
| OH-06 | Confirmed | recovery names existed without a running recipe/handler engine | High |
| OH-07 | Confirmed | recovery factory could imply success without verified retry | High |
| OH-08 | Partially fixed | several provider paths exist; support and docs were overstated | High |
| OH-09 | Confirmed | free proxy scraping had no provider/health abstraction | Medium |
| OH-10 | Confirmed | README counts were hand-written | Medium |
| OH-11 | Confirmed | no breaker/recovery/classification/doc-claim coverage | High |

At the time of this baseline, AI Scraper was not present in the supplied workspace,
so no AI Scraper change was claimed here. The later Prime integration and its test
evidence are recorded in `docs/AI_SCRAPER_REMAINING_WORK.md` and
`docs/IMPLEMENTATION_STATUS.md`.
