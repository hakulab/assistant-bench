# Testing

Verification commands live in [AGENTS.md](../../AGENTS.md#verification).

## Placement

Python tests mirror package paths under [tests/](../../tests/), with shared builders and stubs in [support.py](../../tests/support.py) (imported as `support`) and data fixtures in [tests/fixtures/](../../tests/fixtures/). Group each function's tests in a matching class in module order, nesting methods under their type.

Vitest tests live beside their modules, except page and built-site tests under [web/src/test/](../../web/src/test/), because Astro treats every file in `pages/` as a route. Never build the same site root concurrently, which races Astro's cache.

## Models and Harbor

No test may read local credentials or call a real model. Isolate working directories, reports, caches, and endpoint settings. Use invented fixture names, `endpoint` fixtures for models, and local databases or mocked transports for D1.

Most tests use [tests/fixtures/models.toml](../../tests/fixtures/models.toml), while CLI and committed-system checks also validate the committed catalog. Harbor upgrades require real host and Docker trials, including CLI reuse and log inspection for operations Harbor refuses without failing the job.

Vote-store fixtures apply [web/migrations/](../../web/migrations/) to disposable databases. Worker tests use the `local` environment, and CLI tests substitute local stores for cloud D1.

## Cross-Checks and the Report Fixture

The ranking fit is cross-checked against statsmodels, including unanimous wins. Python and site tests share synthetic rounds and `report.schema.json` in [tests/fixtures/](../../tests/fixtures/).

Regenerate stale fixtures with `uv run pytest --update-fixtures`, inspect the diff, and commit it. Updates run in one process so workers cannot read files mid-rewrite.

## Accessibility

[site.test.ts](../../web/src/test/site.test.ts) runs axe-core (including `target-size`) in Chromium across both themes after hydration, aborting unmocked requests and failing on any violation, page error, or console error. `PlotFigure.test.tsx` checks chart ARIA in jsdom without color rules.

## Docker Trials

`pyproject.toml` deselects `docker` tests by default. Run them with `uv run pytest -m docker` against a running Docker daemon, which builds the smoke task image on first use.

Exercise oracle, nop, and terminal agents with loopback stubs. Verify request settings, reuse without a new request, and regrading that preserves the solution identity and diff. Keep keys out of job files.

Installed-agent trials fetch checksum-verified official CLI releases through a fixture that permits only those HTTPS GET paths. Check tool execution, native trajectories, usage, and diff collection.

## Parallel Runs

Tests must stay independent of order and shared state, isolating resources because timed-out workers can exit without teardown. Bind listening subprocesses to port 0 and report the assigned port. Probing a free port races other workers.

Pass `-n 0` for targeted runs and set `PYTEST_XDIST_AUTO_NUM_WORKERS` to cap workers on shared hosts.

## Coverage

`uv run pytest` writes `coverage.xml`, omitting unreachable `case _: assert_never(...)` arms. `pnpm test` writes `coverage/lcov.info`, omitting shadcn/ui copies and test helpers. [CI](ci.md#checks) uploads both to Codecov.
