# Running

Point the bench at a model endpoint, validate and run families, collect outputs, manage voting, and close rounds. [Quickstart](quickstart.md) covers initial setup.

## The Model Endpoint

Every system calls its configured API at the endpoint in `.env`, which `bench` loads from the working directory or a parent: OpenAI-compatible Chat Completions or Responses, or Anthropic Messages (`api = "anthropic-messages"`). Copy [`.env.example`](../../.env.example) and fill in:

| Variable                        | Value                                                                                                                                     |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `BENCH_API_BASE_URL`            | OpenAI-compatible base URL, including `/v1`                                                                                               |
| `BENCH_ANTHROPIC_BASE_URL`      | Messages API base URL, to which the SDK appends `/v1/messages`. Required for Messages systems                                             |
| `BENCH_API_KEY_FILE`            | File holding the API key, keeping the key out of the checkout                                                                             |
| `BENCH_API_CA_FILE`             | Optional. CA bundle for an endpoint whose certificate the system store does not trust                                                     |
| `BENCH_API_HEADERS`             | Optional. JSON object of ordinary extra request headers                                                                                   |
| `BENCH_API_SECRET_HEADERS_FILE` | Optional. File holding a JSON object of confidential extra request headers                                                                |
| `BENCH_API_LOCAL_ADDRESS`       | Optional. Local IP address for outgoing connections (such as `0.0.0.0` for IPv4). A bound client connects directly and ignores proxy vars |

Both APIs share the key file, CA bundle, headers, and local address. Confidential header values belong in `BENCH_API_SECRET_HEADERS_FILE`, and artifacts and receipt metadata are audited against those values and sent authentication headers. `BENCH_API_HEADERS` cannot set `Authorization`, `Proxy-Authorization`, or `x-api-key`, and header names must be unique ignoring case across both maps. Without `BENCH_API_LOCAL_ADDRESS`, the client honors `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and `NO_PROXY`.

## Checking a Family

```bash
uv run bench check
uv run bench check smoke-text
uv run bench check coding-repo --task <task>
```

`bench check` validates each named family, or every family when none is named, and `--task` narrows one task family. Case families render into Harbor tasks without Docker or an endpoint. Task families also run each task's reference solution and a do-nothing agent under Docker, as [Authoring](authoring.md#tasks) describes. Checks read committed sources by default, and `--private` adds cases from the pinned private repository (requiring GitHub auth but no D1 access).

## Setting Up Private D1

Runs and collection use the `DB` binding in `web/wrangler.toml`'s `private` environment. On a new database, apply the [voting migrations](#setting-up-a-vote-store) with `--env private` first. Wrangler does not track the numbered runtime SQL files in [`src/assistant_bench/sql/private/`](../../src/assistant_bench/sql/private/), so inspect remote definitions, apply each missing file in numeric order only when all its objects are absent (resolving any partial or differing definition first), and re-run the schema query to verify:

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

`bench systems` lists runnable `<family>/<model-effort>` IDs and conditions. Omitting selectors in `bench run` runs every family with listed systems, naming families narrows to them, repeatable `--system` accepts qualified or unqualified IDs, and `--condition` selects a condition (`default` for bare, or a named condition) with or without `--system`. Case trials need no Docker, while task trials run under Docker, and installed agents require a named local Unix-socket or Docker Desktop `DOCKER_CONTEXT` (standalone `DOCKER_HOST` and SSH or TCP contexts are unsupported because the model proxy runs on the host). Runs require a clean revision on canonical GitHub `main`, an authenticated `BENCH_DATA_REPOSITORY`, and [private D1 credentials](#voting), as [Data](../conventions/data.md#the-data-directory) explains.

Before family trials start, `bench run` evaluates the system's route canary. When Harbor exits (including on failure), it stages completed artifacts on a private `artifacts/<run_id>` branch and prints its review PR. Review and merge each PR before running `bench collect` or resuming that family so the command can audit the merged payload, register its canonical commit, and settle paid claims. A PR API failure recovers on rerun without another model call, a closed unmerged PR must be reopened, and a process killed before sealing receipts stops affected commands until inspected. Trial reuse, environment shifts when adding or removing the only installed agent, and task or case version bumps follow [Architecture](../design/architecture.md#reruns). Fingerprint conflicts and adding or removing systems follow [Systems](../design/systems.md#fingerprints) and [Authoring](authoring.md#systems).

## Collecting Outputs

```bash
uv run bench collect
uv run bench collect smoke-text
```

`bench run` collects its own trials, and closing a `tests` family re-collects them. `bench collect` re-collects on demand from registered artifacts, sealing a new output generation in private D1 according to [Architecture](../design/architecture.md#reruns). The summary lists errors, gate failures, unsolved tasks, and ledger spend. [Reports](../design/reports.md#results) defines aggregate denominators and missing-cost labels.

## Spend and Budgets

```bash
uv run bench spend
uv run bench spend --system coding-repo/opus-5.5-high --condition installed
```

Private D1 stores frozen prices before attempts start, admits each paid request before dispatch, and records terminal receipts upon confirmation. Unknown costs use the system's own mean tokens per measured response or borrow the costliest family peer's mean, pricing the peer's cache reads and writes as plain input. When no system has measured usage, estimates show a context-plus-completion ceiling excluded from budget checks. The ceiling uses the highest configured input rate, including cache reads and known cache writes. Canaries require a known cache write price for an upper bound.

Before Harbor starts, `bench run` prints pending trials and projected cost. When `budget_usd` is set and known plus imputed spend and estimable projections exceed it, the entire run refuses before any job starts. Priced systems without prior usage warn that the run can exceed the budget, while unpriced or regrade-only runs never refuse. `bench spend` takes the same selectors as `bench run` to preview the ledger and projection without executing.

### Model Swaps

[Route canaries](../design/systems.md#model-swaps) run before pending family trials and are recorded separately in private D1. A failed probe or detected swap refuses the run, and `bench arena prepare` and `bench close` on a `tests` family refuse a pool showing a swap. After confirming a route change is benign, clear its baseline with `uv run bench reset-canary <family>/<model-effort>` (optionally `--condition`), which preserves probe records and spend. A changed model requires a new system name per [Authoring](authoring.md#systems).

## Voting

Public production voting requires `public_voting = true` in `family.toml`. Cloud commands need a Cloudflare API token with D1 Edit. Set one credential source in `.env`: `BENCH_D1_TOKEN_FILE` (a file holding the token) or `BENCH_D1_ENV_FILE` (a dotenv file defining `CLOUDFLARE_API_TOKEN`, read without variable expansion).

```bash
uv run bench arena prepare writing-zh production
uv run bench arena inspect <publication-id>
uv run bench arena publish staging <publication-id>
uv run bench arena publish production <publication-id>
uv run bench arena status production writing-zh
```

`prepare` pins an existing sealed generation in private D1 (run `bench collect` first when outputs are missing or stale). Review `inspect` before publishing that ID. Re-publishing the same ID is idempotent, and an interrupted publish completes on rerun. [Arena](../design/arena.md#publication-and-closing) describes publication contents and case splits.

### Private Voting

```bash
uv run bench arena prepare writing-zh private
uv run bench arena inspect <publication-id>
uv run bench arena publish private <publication-id>
```

Use the private store for held-out and transcript-derived cases and families without `public_voting`. Inspect with `bench arena status private` and `bench arena votes private <family>`.

### Setting Up a Vote Store

`web/wrangler.toml` names each target's database and `web/migrations/` holds its schema. Create a missing database, record its `database_id` under `[[env.<target>.d1_databases]]`, apply migrations (CI applies production migrations on deploy, while staging is applied manually), pipe each target's `secrets.required` keys directly into Wrangler (using the Turnstile secret matching `TURNSTILE_SITEKEY`, plus Access identity secrets on private targets), and deploy a branch to staging when testing:

```bash
pnpm --filter web exec wrangler d1 create assistant-bench-arena-staging
pnpm --filter web exec wrangler d1 migrations apply DB --env staging --remote
openssl rand -base64 32 | pnpm --filter web exec wrangler secret put ACTOR_KEY --env staging
openssl rand -base64 32 | pnpm --filter web exec wrangler secret put IP_TAG_KEY --env staging
pnpm --filter web exec wrangler secret put TURNSTILE_SECRET --env staging
pnpm build
pnpm --filter web exec wrangler deploy --env staging
```

Rotate `ACTOR_KEY` or `IP_TAG_KEY` only on a leak, since rotating them signs browsers out, reorders pairs, or resets network tags.

### Moderation

Copy opaque network tags and browser IDs from `bench arena votes` listings, then pass exactly one of `--ip-tag`, `--actor`, or repeatable `--vote` to `exclude` or `restore`:

```bash
uv run bench arena votes production writing-zh
uv run bench arena votes production writing-zh --by actor
uv run bench arena votes production writing-zh --ip-tag <tag>
uv run bench arena exclude production writing-zh --reason <text> --ip-tag <tag>
uv run bench arena restore production writing-zh --vote <id> --vote <id>
```

[Arena](../design/arena.md#moderation) describes exclusion scope and review signals.

## Closing a Round

```bash
uv run bench close writing-zh
uv run bench close writing-zh --snapshot <snapshot-id>
```

Close a voted family from its current vote pool or replay a sealed snapshot with `--snapshot <id>`, or close a `tests` or `checkers` family from its collected generation. Commit `reports/<family>/<round>.json` through a PR. [Reports](../design/reports.md#closing-a-round) describes the frozen evidence.
