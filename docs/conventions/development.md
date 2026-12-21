# Development

## Dev Shell

Follow [Quickstart](../guide/quickstart.md#setup) for checkout and browser setup. Editors use the root `.venv`.

The Worker's disposable `local` environment uses always-passing Turnstile test keys. Production, staging, and private stores remain separate ([Arena](../design/arena.md#vote-store)).

Host and authored task code share strict typing in `pyproject.toml`. Missing library metadata is allowed. Missing imports and unknown or incompatible API types are errors. Starters resolve only their own modules. References and hidden tests resolve the reference package.

## Pre-Commit Hooks

`flake.nix` enables devkit's [pre-commit hooks](https://github.com/hakulab/devkit/blob/v11/docs/hooks.md). [AGENTS.md](../../AGENTS.md#verification) lists other checks. Leave deliberately broken regression patches unformatted and untyped so the verifier tests their failure. Other authored task code follows host formatting and spelling.

## Where Settings Live

CLI arguments select targets. Generated Harbor job configs stay out of version control.

| Setting                              | Owner                                                                                                                                                                                                              |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Model catalog                        | `models.toml`                                                                                                                                                                                                      |
| Benchmark settings                   | `systems.toml`, `family.toml`                                                                                                                                                                                      |
| Protocol versions                    | `pyproject.toml`                                                                                                                                                                                                   |
| Tool policies                        | Each tool's config                                                                                                                                                                                                 |
| Credentials and environment settings | Environment variables for [endpoint](../guide/running.md#the-model-endpoint), [cloud credentials](../guide/running.md#voting), [private sources and cache](data.md#the-data-directory), [deployment](ci.md#deploy) |

## Toolchain and Pins

`uv` installs CPython from `.python-version` and holds patch releases until `uv python upgrade`. On NixOS, enable `programs.nix-ld` with C++ runtime and `zlib` for Linux wheels.

Review `uv.lock` and `pnpm-lock.yaml` updates for behavioral impact, follow [Systems](../design/systems.md#fingerprints) on fingerprint changes, and update the GitLab Pages pin checked by `pages-pnpm` when upgrading pnpm.
