# AGENTS.md: assistant-bench

Read the area conventions below before editing. [Documentation](docs/README.md) covers setup, operation, and design.

## Read Before You Edit

| When the change touches                                                       | Read                                      |
| ----------------------------------------------------------------------------- | ----------------------------------------- |
| Python code or tests                                                          | [Python], [module map], and [Testing]     |
| The site, voting Worker, or vote store (`web/`, `src/assistant_bench/arena/`) | [TypeScript], [Site], and [Arena]         |
| A case, family, `models.toml`, or `systems.toml`                              | [Authoring], [Systems], and [family docs] |
| Case sources, outputs, or private D1                                          | [Data] and [Running]                      |
| Ranking or the report schema                                                  | [Ranking] and [Reports]                   |
| PRs or issues                                                                 | [GitHub]                                  |
| The dev shell, hooks, toolchain, workflows, or CI                             | [Development] and [CI]                    |

## Rules for Every Change

- Never bypass the pre-commit hooks, and never run paid model calls in CI (tests reach models only through the stub endpoint in `tests/support.py`).
- Commit only synthetic or public cases to this repository. Keep transcript-derived and held-out cases, trial artifacts, runtime outputs, internal hostnames, operator or product names, endpoint-specific headers, registry mirrors, tokens, and local paths out of committed files, fixtures, log lines, issues, and PRs, as [Data] describes.
- Name key files by path in `.env` and never put key values in `.env`, fixtures, log lines, or Harbor job configs. Harbor writes agent `kwargs` and `env` into `config.json`, so secrets reach agents only through file paths.
- Keep no general compatibility layers, data migrations, ID aliases, redirects, or case lineage. Keep guards that refuse mismatched data and delete superseded state once replaced. The arena's [ballot retention and D1 schema rules][Arena] are exceptions.
- Only `bench close` writes under `reports/`, holding aggregates under public system names alone. `bench` takes only selector arguments and reads settings from `models.toml`, `systems.toml`, and `family.toml`.
- In committed files, state each convention on its own terms and never name repositories that conventions, layout, or design were drawn from. Research notes and design pages may cite the external benchmarks, papers, and tools whose methods the bench uses.

## Verification

Run after implementation and before review:

```bash
nix develop -c run-hooks                              # Pre-commit hooks, including mypy, on all files
uv run basedpyright                                   # Shared editor type policy
uv run pytest                                         # Tests needing no Docker, with coverage
uv run bench fingerprints                             # Fingerprints against closed reports
uv run pytest -m docker                               # Harbor trials under Docker, needing no secrets
pnpm lint                                             # Site lint
pnpm typecheck                                        # Site and voting Worker type check
pnpm test                                             # Site and voting Worker tests with coverage
pnpm build                                            # Build site from reports/
nix flake check                                       # GitLab Pages pins
```

[CI](docs/conventions/ci.md#checks) lists which job runs each check.

[Arena]: docs/design/arena.md
[Authoring]: docs/guide/authoring.md
[CI]: docs/conventions/ci.md
[Data]: docs/conventions/data.md
[Development]: docs/conventions/development.md
[GitHub]: docs/conventions/github.md
[Python]: docs/conventions/python.md
[Ranking]: docs/design/ranking.md
[Reports]: docs/design/reports.md
[Running]: docs/guide/running.md
[Site]: docs/design/site.md
[Systems]: docs/design/systems.md
[Testing]: docs/conventions/testing.md
[TypeScript]: docs/conventions/typescript.md
[family docs]: docs/design/families/
[module map]: docs/design/architecture.md#module-map
