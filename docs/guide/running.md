# Running

See [Quickstart](quickstart.md) for initial setup.

## The Model Endpoint

`bench` loads `.env` from the working directory or a parent ([`.env.example`](../../.env.example)). OpenAI Chat Completions, OpenAI Responses, and Anthropic Messages share credentials and connection settings.

| Variable                        | Purpose                                                            |
| ------------------------------- | ------------------------------------------------------------------ |
| `BENCH_API_BASE_URL`            | OpenAI-compatible URL with `/v1`                                   |
| `BENCH_ANTHROPIC_BASE_URL`      | Messages URL (appends `/v1/messages`), required for Messages       |
| `BENCH_API_KEY_FILE`            | Path to an API key file outside the checkout                       |
| `BENCH_API_CA_FILE`             | Optional CA bundle for certificates outside the system trust store |
| `BENCH_API_HEADERS`             | Optional JSON object of ordinary request headers                   |
| `BENCH_API_SECRET_HEADERS_FILE` | Optional path to a JSON file of confidential request headers       |
| `BENCH_API_LOCAL_ADDRESS`       | Optional local IP for direct connections                           |

Artifacts and receipts are audited against `BENCH_API_SECRET_HEADERS_FILE` values and sent auth headers. `BENCH_API_HEADERS` forbids `Authorization`, `Proxy-Authorization`, and `x-api-key`, and header names must be case-insensitively unique across `BENCH_API_HEADERS` and `BENCH_API_SECRET_HEADERS_FILE`. When `BENCH_API_LOCAL_ADDRESS` is unset, HTTP clients honor `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and `NO_PROXY`.

## Checking a Family

```bash
uv run bench check
uv run bench check smoke-text
uv run bench check smoke --task echo
```

Without family names, `bench check` checks every family. `--private` adds pinned private sources (GitHub auth, no D1). Cases render without Docker or an endpoint, while tasks run `oracle` and `nop` under Docker ([Authoring](authoring.md#tasks)).

## Setting Up Private D1

Runs and collection use the private environment's `DB` binding in `web/wrangler.toml`. Apply [voting migrations](#setting-up-a-vote-store) (`--env private`) on a new DB first. Wrangler skips [`src/assistant_bench/sql/private/`](../../src/assistant_bench/sql/private/), so query remote objects, apply missing numbered files in order only when all their objects are absent (resolve drift first), and re-query.

```bash
pnpm --filter web exec wrangler d1 execute DB --env private --remote --command 'SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY name'
pnpm --filter web exec wrangler d1 execute DB --env private --remote --file "../src/assistant_bench/sql/private/<filename>"
```

## Running a Family

```bash
uv run bench systems instructions-format
uv run bench run
uv run bench run smoke-text
uv run bench run --system instructions-format/gpt-6.2-sol-high --condition prompted
```

`bench systems` lists `<family>/<model-effort>` IDs and conditions. With no selectors, `bench run` runs every family with a roster. Repeatable `--system` takes qualified or unqualified IDs, and `--condition` (`default` or named) works standalone.

Runs require a clean revision on canonical GitHub `main`, authenticated `BENCH_DATA_REPOSITORY`, and [private D1 credentials](#voting) ([Data](../conventions/data.md#the-data-directory)). Cases skip Docker, tasks use Docker, and installed agents require a named Docker context backed by a local Unix socket or Docker Desktop (`DOCKER_CONTEXT`). The host model proxy does not support standalone `DOCKER_HOST` or SSH and TCP contexts.

`bench run` checks route canaries before pending trials. When Harbor exits, including on failure, it stages completed artifacts on `artifacts/<run_id>` in the private data repository and prints the review PR. Unmerged PRs block `bench collect` and further `bench run` calls for that family; review the payloads and merge each PR so `bench collect` or the next `bench run` can register the commit and settle paid claims.

PR API failures recover on rerun without model calls, closed unmerged PRs must be reopened, and processes killed before sealing receipts block affected commands until inspected. See [Architecture](../design/architecture.md#reruns) for reruns, version bumps, and installed-agent environment shifts, plus [Systems](../design/systems.md#fingerprints) and [Authoring](authoring.md#systems) for fingerprints.

## Collecting Outputs

```bash
uv run bench collect
uv run bench collect smoke-text
```

`bench run` collects its trials automatically, and `bench close` re-collects `tests` families. `bench collect` seals a new private D1 generation from registered artifacts ([Architecture](../design/architecture.md#reruns)), reporting errors, gate failures, unsolved tasks, and spend ([Reports](../design/reports.md#results)).

## Spend and Budgets

```bash
uv run bench spend
uv run bench spend --system coding-repo/opus-5.5-high --condition installed
```

`bench` records frozen prices in private D1 before attempts, admits paid requests before dispatch, and logs terminal receipts on confirmation. Canaries require a known cache write price for an upper bound. `bench spend` previews the spend ledger and cost projections using the same selectors as `bench run`.

Unknown costs use the system's mean tokens per measured response or the costliest family peer's mean (pricing peer cache reads and writes as plain input). Without measured usage, estimates show a context-plus-completion ceiling priced at the highest configured input rate (including cache reads and known cache writes), and budget checks exclude that ceiling.

`bench run` prints pending trials and projected cost first. If known spend, imputed spend, and estimable projections together exceed `budget_usd`, the bench stops before starting any job.

A priced system without usable history borrows a family peer's estimate. Without either source, its pending work adds no projected cost and a configured budget triggers a warning. The budget check permits runs with no priced pending trials.

### Model Swaps

[Route canaries](../design/systems.md#model-swaps) run before pending trials and log separately in private D1. A failed probe or detected swap stops the run. `bench arena prepare` rejects a pool showing a swap, as does `bench close` for a `tests` family.

```bash
uv run bench reset-canary instructions-format/gpt-6.2-sol-high --condition prompted
```

After verifying a benign route change, reset its baseline. The bench retains probes and spend. Changed models need new system names ([Authoring](authoring.md#systems)).

## Voting

Public production voting requires `public_voting = true` in `family.toml`. Cloud commands need a Cloudflare API token with D1 Edit from one credential source in `.env`.

- `BENCH_D1_TOKEN_FILE` points to a file holding the token.
- `BENCH_D1_ENV_FILE` points to a dotenv file defining `CLOUDFLARE_API_TOKEN`, read without variable expansion.

```bash
uv run bench arena prepare writing-zh production
uv run bench arena inspect <publication-id>
uv run bench arena publish staging <publication-id>
uv run bench arena publish production <publication-id>
uv run bench arena status production writing-zh
```

`prepare` pins a sealed private D1 generation (run `uv run bench collect` if it is missing or stale). Review the `inspect` output before publishing. Publishing is idempotent and resumes after interruption ([Arena](../design/arena.md#publication-and-closing)).

### Private Voting

Use target `private` with the same `prepare`, `inspect`, and `publish` flow for held-out, transcript, or non-`public_voting` families.

```bash
uv run bench arena status private
uv run bench arena votes private writing-zh
```

### Setting Up a Vote Store

Record each `database_id` under `[[env.<target>.d1_databases]]` in `web/wrangler.toml`. CI runs `web/migrations/` on production deploy (staging is manual). Pipe generated keys or redirect secret files into Wrangler for each target's `secrets.required` keys (Turnstile matching `TURNSTILE_SITEKEY`, plus Access identity secrets on private targets).

```bash
pnpm --filter web exec wrangler d1 create assistant-bench-arena-staging
pnpm --filter web exec wrangler d1 migrations apply DB --env staging --remote
openssl rand -base64 32 | pnpm --filter web exec wrangler secret put ACTOR_KEY --env staging
openssl rand -base64 32 | pnpm --filter web exec wrangler secret put IP_TAG_KEY --env staging
pnpm --filter web exec wrangler secret put TURNSTILE_SECRET --env staging
pnpm build
pnpm --filter web exec wrangler deploy --env staging
```

Rotate `ACTOR_KEY` or `IP_TAG_KEY` only after a leak. Rotation signs browsers out, reorders pairs, or resets network tags.

### Moderation

```bash
uv run bench arena votes production writing-zh
uv run bench arena votes production writing-zh --by actor
uv run bench arena votes production writing-zh --ip-tag <tag>
uv run bench arena exclude production writing-zh --reason <text> --ip-tag <tag>
uv run bench arena restore production writing-zh --vote <id> --vote <id>
```

Copy opaque network tags or browser IDs from `votes`, and pass one selector (`--vote` may be repeated) to `exclude` or `restore` ([Arena](../design/arena.md#moderation)).

## Closing a Round

```bash
uv run bench close writing-zh
uv run bench close writing-zh --snapshot <snapshot-id>
```

Close voted families from live votes or `--snapshot`, or `tests` and `checkers` from collected generations. Commit `reports/<family>/<round>.json` via PR ([Reports](../design/reports.md#closing-a-round)).
