# Quickstart

## Requirements

| Requirement                                                                  | Scope                                                                                                                                   |
| ---------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| [Nix](https://nixos.org/download) with flakes                                | Toolchain (`uv` downloads CPython)                                                                                                      |
| [nix-ld](https://github.com/nix-community/nix-ld) (`programs.nix-ld.enable`) | NixOS ([Development](../conventions/development.md#toolchain-and-pins))                                                                 |
| Running Docker daemon                                                        | Task containers (case trials run on host)                                                                                               |
| Model endpoint, API key                                                      | Families that call models ([Running](running.md#the-model-endpoint))                                                                    |
| Authenticated private data repository, private D1 credentials                | Generation and collection ([Data](../conventions/data.md#the-data-directory), [Running](running.md#voting)). Public checks need neither |

## Setup

Run these commands in each checkout or worktree.

```bash
nix develop                                     # Dev shell with uv, Node.js, and the hooks
uv sync                                         # Virtualenv with Harbor and the bench
pnpm install                                    # Site and vote page dependencies
cp .env.example .env                            # Then fill in the endpoint variables
```

With [direnv](https://direnv.net), run `direnv allow` once to auto-load `.envrc`.

### Site Verification

`pnpm test` installs the matching Chromium headless shell and runs the site and voting Worker tests. Later runs reuse the browser cache.

## The Smoke Families

The `smoke` task has tests and a reference solution. In `smoke-text`, each selected system answers the same two cases.

```bash
# Check the reference solution and do-nothing agent, with no endpoint
uv run bench check smoke

# List the runnable systems and generate both sides of a pair
uv run bench systems smoke-text
uv run bench run --system smoke-text/opus-5.5-high --system smoke-text/gpt-6.2-sol-high
```

Choose two listed systems whose [model routes](../../models.toml) your endpoint serves. Each case runs once per selected system. Route canaries can also send requests.

Review and merge each private [artifact PR](running.md#running-a-family), then repeat the command to seal the outputs in private D1.

The next run reuses matching completed trials and retries confirmed terminal failures. Inspect uncertain paid requests before retrying.

Use the [private vote store](../design/arena.md) for `smoke-text`. To vote publicly, pick an eligible family on the [vote page](https://bench.hakula.xyz/vote/). A reviewed publication needs two different passing responses to the same case to offer a pair.
