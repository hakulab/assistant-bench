# Coding

`coding-repo` tests agent repository work across unfamiliar Python projects. Hidden tests decide pass or fail, and collection records each solution diff.

The family uses the votes scorer with `public_voting = true`. `bench arena prepare` stages a publication in private D1. An operator inspects it and publishes its exact ID for production voting on committed synthetic tasks. `public = false` keeps the results board hidden. See [Arena](../arena.md#publication-and-closing).

## Task Sourcing

Tasks are synthetic Python 3.14 standard-library applications using `unittest` with no lockfiles. Instructions, candidate-visible docs, and named standards define every hidden-test requirement.

Harder tasks report symptoms or state contracts without spelling out consequences. Starters fail through state defects or missing integrations, and references supply complete fixes and focused regression tests.

Task `[metadata]` records the authoring model in `author` and vendor in `author_vendor` independently of benchmark participants. Held-out tasks live in the private repository under `cases/coding-repo/<task>/`, following [Data](../../conventions/data.md#data-classes), to prevent overfitting to public tasks.

## Task Conventions

Tasks follow [Authoring](../../guide/authoring.md#tasks) and the root [formatting, spelling and typing policy](../../conventions/development.md#dev-shell) across starters, references, hidden tests, scenarios, and verifier scripts.

| Aspect            | Requirement                                                                                                                                                                                                                 |
| ----------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Image             | `python:3.14.10-slim-trixie` with `git` and `tmux`, fixed locale, time zone, and commit dates for importing `environment/app/` at `/app` as `chore: import project`                                                         |
| Container         | No network, 2 CPUs, and 2,048 MB memory for both agent and verifier containers                                                                                                                                              |
| Timeouts          | 300 s per run (workspace and hidden) and a 900 s watchdog. Keep reference runs near a tenth of 300 s on a loaded host. Timeouts earn reward 0                                                                               |
| Shared assets     | Author shared container, solution, and verifier files in [shared/](../../../families/coding-repo/shared/), sync additions and removals with `uv run python -m assistant_bench.task_assets`, and bump affected task versions |
| Reference overlay | `solution/solve.sh` copies `solution/app/` over `/app`. Include unchanged modules of any edited package for basedpyright and mirror starter edits there                                                                     |

Reward 1 requires at least one passing workspace test with zero failures, run in a scratch copy of `/app`, followed by every hidden test passing with zero skips. Before writing the reward, `tests/test.sh` deletes planted `reward.json` and `reward.txt` files from Harbor's writable log mount.

Every instruction states the 300 s limit, two CPUs, and unprivileged execution from a copy of `/app` the code may not write.

| Boundary            | Enforcement                                                                                                                                                                                                                                                                            |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Container split     | The verifier runs in a separate container receiving only `/app`, isolating its interpreter and `/tests` from agent execution                                                                                                                                                           |
| Process privilege   | Trusted assertions under `tests/hidden/` import only the standard library and `tests/sandbox.py`, keeping `/app` off `sys.path`. Candidate code runs in child processes as `nobody` via `tests/scenarios/` (`sandbox.observe`, `sandbox.start`, `sandbox.spawn`, including coroutines) |
| Root cleanup        | `verify.py` runs as root, blocks `nobody` from reading `/tests`, and kills all `nobody` processes after each run, each test, and before exit                                                                                                                                           |
| Observation channel | Assertions read only JSON scenario outputs and `http.client` responses, never application-written files directly. Check persisted state through the app API or sandboxed stdlib reads                                                                                                  |

Because scenarios run inside the application process, isolation cannot stop a solution written against public scenarios from memorizing observations or disarming instrumentation. Held-out tasks in `cases/coding-repo/` mitigate that contamination.

Repository tests run the real verifier against starters, references, broken-reference patches, and bypass attempts. They require only references to pass and verify planted reward cleanup, workspace verdict rules, and trusted import boundaries. Candidates add focused regression tests.

## Scoring

`tests` is the sole gate, failing whenever reward is below 1. Collection stores the gate verdict alongside the diff. Tests-only task revisions regrade stored solutions without new model calls.

## Collected Diffs

Collection diffs `/app` against `environment/app/`, excluding repository history and Python tool caches. Reviewers see repository conventions only where the diff touches them.
