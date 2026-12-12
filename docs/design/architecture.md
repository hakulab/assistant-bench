# Architecture

Harbor schedules trials, runs containers and verifiers, and records every job. The [bench package](../../src/assistant_bench/) defines the evaluation and publication pipeline.

## Module Map

| Start here                      | Responsibilities                                                                     |
| ------------------------------- | ------------------------------------------------------------------------------------ |
| `cli.py`, `canaries.py`         | Benchmark commands and route probes                                                  |
| `families.py`, `tasks.py`       | Family definitions, case rendering, and task versions                                |
| `harnesses/`, `spend.py`        | Host runs, agent adapters, credential proxy, receipts, and spend budgets             |
| `execution.py`, `collection.py` | Lifecycle claims, immutable archives, collection pointers, and fingerprinted outputs |
| `scoring/`, `arena/`            | Checkers, gates, vote models, reviewed arena publications, and report closing        |
| `database.py`, `schema.py`      | SQL Core compiler, SQLite and D1 adapters, and schema mirrors                        |

## Import Layers

A module may import peers and modules in lower layers.

1. `cli`, `ci`, `task_assets`
2. `arena.commands`
3. `canaries`, `collection`, `execution`, `runtime`, `arguments`
4. `tasks`, `spend`
5. `jobs`
6. Remaining `arena` modules
7. `report`, `resolution`
8. `outputs`, `harnesses`, `scoring`
9. `families`, `catalog`, `state`
10. `artifacts`, `database`, `generation`, `git`, `messages`, `paths`, `diffs`, `html`, `schema`

Keeping `families` and `outputs` below `collection`, `tasks`, and `jobs` separates arena and report reads from Harbor job code. Placing `report` below `arena` exposes report inputs and scoring dispatch for vote cuts. Group related modules into a subpackage when they grow independently.

## Families and Scorers

A family contains single-call cases or authored agent tasks. See [Authoring](../guide/authoring.md). Cases skip verifiers and apply family gates, and tasks run tests for rewards and capture workspace diffs when voters judge solutions.

| Scorer     | Sources        | Ranking                                                       |
| ---------- | -------------- | ------------------------------------------------------------- |
| `votes`    | Cases or tasks | Blind pairwise votes, with gate failures settling comparisons |
| `tests`    | Tasks          | [Mean pass rate across tasks](ranking.md#test-pass-rates)     |
| `checkers` | Cases          | Binary passes across applicable format rules                  |

Adding a scorer requires collection, closing, a report variant, and site views. Exhaustive matches on scorer settings turn missing handlers into type errors.

## Data Flow

Runs pin implementation and source revisions before creating disposable workspaces, and private D1 records request admission and measured usage. Completed artifacts stage on private Git branches for reviewed PRs, including after failed runs.

After merge and a canonical payload audit, registration and authorized claim settlement commit atomically. Collection seals immutable output generations in private D1 from registered artifacts and can repeat from pinned sources, collection code, and public labels. Check jobs never enter collection.

The `checkers` scorer evaluates collected replies locally, keeping case context, coverage targets, and grader revision outside rendered instructions, task versions, and system fingerprints. Recollection updates verdicts on existing replies, and closing requires one current verdict per configured system and case.

An [arena publication](arena.md) freezes a generation for voting. Closing writes an aggregate [report](reports.md) from publication facts and counted votes, or from tests or checker verdicts. [Running](../guide/running.md) covers commands and recovery.

## Reruns

Each `bench run` lists earlier family jobs as diff sources, so Harbor skips completed trials matching task version, environment, and agent config. Agent config includes the recorded family key distinguishing same-model, same-effort conditions ([Systems](systems.md#retained-trial-identities)).

- Adding a system generates only its trials unless it changes the [family's environment](systems.md#harnesses), which reruns the family's trials.
- Comparison runs use a disposable copy of a verified source trial lock, rebinding only `model_name` and `concurrency_group` when all other agent fields match. New requests follow the current route and raw archives remain intact.
- `bench check` and `bench run` render cases in disposable workspaces, hashing instruction, task name, and agent timeout into `tasks.TASK_VERSION` build metadata so edited cases rerun across systems. Collection derives expected versions from pinned sources and render settings, blocking stale local task directories.
- Authored tasks follow [Authoring](../guide/authoring.md#tasks) version bumps. `bench check` and `bench run` first name any authored task or rendered case whose content differs from an earlier trial at the same version. A Harbor upgrade altering a `task.toml` default aborts the job ([Harbor](../research/harbor.md#quirks-of-the-pinned-release)).
- A verifier-only change regrades solutions with no new inference. Collection follows each regrade's source-trial chain to keep the originating job, trial, diff, tokens, latency, and votes with the regrade's reward and verdict, keeping one output per solution across repeated regrades.

Reused trials retain their original job identity, so collection restores the family's recorded job artifacts and applies three selection rules.

- Keep trials of current tasks only at the exact version or the same major and minor with another patch, matching Harbor's reuse rule.
- Require a listed system, current agent configuration and environment, matching verifier-disable setting, and matching generation inputs for the originating solution.
- Keep at most `samples` outputs per case, system, and fingerprint (Harbor's rerun slot). Within each slot prefer successful trials, then test-graded errored trials, then ungraded errored trials, breaking ties within each tier by oldest job name (microsecond start time set by `bench`) whatever its reward.
