# Data

## Data Classes

A case declares its data class in `source`. A task sets `source` under `[metadata]` in `task.toml`.

| Source       | Meaning                                     | Case path                      | Task path                         |
| ------------ | ------------------------------------------- | ------------------------------ | --------------------------------- |
| `synthetic`  | Written for the bench                       | `families/<family>/cases.toml` | `families/<family>/tasks/<task>/` |
| `public`     | Public, licensed for redistribution         | `families/<family>/cases.toml` | `families/<family>/tasks/<task>/` |
| `transcript` | Derived from owner transcripts              | Private `cases/<family>.toml`  | Private `cases/<family>/<task>/`  |
| `held-out`   | Withheld to prevent leaderboard overfitting | Private `cases/<family>.toml`  | Private `cases/<family>/<task>/`  |

Every `transcript` case or task must pass `nix shell nixpkgs#gitleaks -c gitleaks dir <path>` before entering the private repository, since every system receives it.

Keep internal hostnames, endpoint operator and product names, endpoint-specific headers, registry mirrors, tokens, and local paths out of committed files, fixtures, logs, issues, and PRs. Configure headers as described in [Running](../guide/running.md#the-model-endpoint). Refer to the service as an OpenAI-compatible endpoint configured in `.env`.

## The Data Directory

| Store                                 | Contents                                                                                    | Lifetime                                                                                  |
| ------------------------------------- | ------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Private Git (`BENCH_DATA_REPOSITORY`) | Private sources, raw trials, committed-case outputs (with endpoint metadata)                | Pinned source revision per run, immutable trial artifacts                                 |
| Private D1                            | Accounting, canaries, collected generations, prepared publications, sealed voting snapshots | Persistent, with prices and source revisions frozen where applicable                      |
| Temporary workspace                   | Rendered tasks, restored artifacts, Harbor jobs                                             | Command lifetime. Deletion mid-run can lose unfinished output.                            |
| `BENCH_DATA_DIR`                      | Verified vendor CLIs under `agents/<harness>/<version>/<platform>/`                         | Disposable cache (`$XDG_DATA_HOME/assistant-bench/` or `~/.local/share/assistant-bench/`) |

`BENCH_DATA_REPOSITORY` names `owner/repository`. `gh` authenticates metadata while native Git uses SSH, so verify `gh auth status` and `ssh -T git@github.com` before running cloud commands.

Register pending trial artifacts and settle authorized paid claims only after the reviewed PR merges and the canonical payload passes audit. Docker runs locally, and completed cloud state survives local cleanup. Canary accounting stays separate from family budgets and preserves probe costs across baseline resets.

New runs and collections require a clean revision in canonical GitHub `main` history. Commands restore that revision's inputs and implementation into the temporary workspace, so local or mirror-only commits cannot create persistent runtime records.

`bench check` validates committed sources without cloud credentials. `bench check --private` also pins private `main` for the run and rejects visible unreferenced entries under private `cases/`, ignoring hidden paths.

Production publications exclude `transcript` and `held-out` cases. The Access-protected private arena accepts them ([Arena](../design/arena.md#publication-and-closing)). Prepared publications pin cases, outputs, and public system labels. Sealed snapshots pin each store's output generation, category order, closing revision, and close time for replay independent of the current family and catalog.
