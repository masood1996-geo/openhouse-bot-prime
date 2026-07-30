# AI Scraper remaining-work plan

AI Scraper was not present in the supplied workspace, so no claim is made that its
current branch was repaired or tested.

The next audit must:

1. Clone the canonical `masood1996-geo/ai-scraper` default branch into its own clean
   checkout and record branch, status, Python/package tooling, license, CI, and all
   baseline test results.
2. Trace `command_safety.py` to real command/action surfaces. Keep it standalone if
   the scraper executes no commands; do not add artificial integration.
3. Inventory every recovery recipe and handler. Replace missing-handler success
   with typed `Applied`, `Unsupported`, `Failed`, or `Skipped by policy` results.
4. Prove that wait time, content length, user agent, cookies/browser state, and
   fallback model changes are consumed by the next real attempt.
5. Add a bounded cleaning-rule candidate, evidence, activation, performance, and
   rollback lifecycle.
6. Separate prompt candidates from accepted versions and require measured minimum
   improvement, domain isolation, cost/latency tracking, and rollback.
7. Describe quality as a heuristic extraction-quality proxy, expose components and
   uncertainty, and add deterministic schema validators.
8. Centralize typed HTTP/browser/LLM failure classification with root-cause
   preservation and a safe unknown fallback.
9. Add the complete mocked unit/integration suite from AS-08 and non-suppressing CI
   gates for tests, lint, format, types, build, CLI smoke, coverage, and dependency
   audit.
10. Rewrite claims and add ADRs for command-safety placement, quality proxy versus
    semantic verification, recovery, learning boundaries, and persistence.

Cross-repository verification must continue to describe AI Scraper and OpenHouse as
separate but conceptually related until imports, dependencies, a submodule, shared
package, or an API contract proves otherwise.
