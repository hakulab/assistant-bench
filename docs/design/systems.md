# Systems

A runnable system pairs a model and effort from [`systems.toml`](../../systems.toml) with its family harness and optional system prompt under `<family>/<model-effort>`. Use that ID in docs, issues, and PRs, adding the condition when relevant and recorded keys for historical identity.

Each condition for a model and effort in a family has its own configuration and fingerprint. Declare systems per [Authoring](../guide/authoring.md#systems), keeping serving routes in [`models.toml`](../../models.toml) and private records.

## Resolution

Each system names a model from the [catalog](#the-model-catalog) and sets a [display name](../guide/authoring.md#systems).

- **Efforts.** Models declaring `efforts` require a matching `effort`, and models omitting `efforts` reject any `effort`. Baseline systems select high effort or its supported equivalent, running at one configured level.
- **APIs.** `api` defaults to `openai-chat-completions` and must appear in the model's `apis`. Native Messages requires `efforts` and uses adaptive thinking. GPT systems use Responses. A failed request keeps its configured effort and transport.
- **Limits and prompts.** Terminus reserves completion space with an input limit of `context_window - max_output_tokens`. The system prompt is read relative to the family directory before hashing or sending.

## Fingerprints

Each system resolves to a canonical `GenerationSpec` (`harness`, canonical catalog `model`, generation `version`, resolved `options`), whose canonical JSON hashes to the 16-hex-character `pool_digest`. Task families bind their harness first, separating case and task identities.

- **`options`.** Resolved `api`, `effort`, completion allowance, SHA-256 `prompt_digest` under `generate` (omitting raw prompt text from public reports and specs), the derived input limit under `terminus-2`, native Messages thinking mode, and pinned CLI version and configuration under installed agents.
- **`version`.** Generation protocol from `pyproject.toml`'s `[tool.assistant-bench]`, locked Harbor version under `terminus-2` and installed agents, and native protocol and API version under native Messages.
- **Excluded.** Serving routes, `n_concurrent`, `concurrency_group`, SDK versions, storage keys, public labels, vendor and pricing metadata, and `context_window` for `generate` and `claude-code`.

Votes and scores pool per `pool_digest`, so catalog edits preserving `GenerationSpec` reuse existing trials. Collections, publications, sealed snapshots, and closed reports store each spec beside its digest for verification.

- **Task key reuse.** A configuration absent from a task family's closed reports can keep its key after a fingerprint change. Archived trials retain the old fingerprint, excluded from Harbor reuse, regrading, and current outputs even after a report freezes the new fingerprint.
- **Voted families.** [Official publication](arena.md#publication-and-closing) also checks evidence in both voting stores before a changed fingerprint can serve under an existing key.
- **Checks.** The [fingerprint check](../conventions/ci.md#checks) (`bench fingerprints`) fails when a runnable configuration diverges from a closed report's frozen fingerprint, skipping entries without recorded fingerprints. A test fails if [`fingerprints.json`](../../fingerprints.json) is stale.
- **Local runs.** `bench run` rejects that mismatch before Harbor starts, even without trials. When retained trials carry another fingerprint, case-family systems and task systems listed in closed reports without a fingerprint require a new name.
- **Retired systems.** [Reports](reports.md#frozen-identity) owns frozen public identities. A retired system carries its latest prior identity into a new report only when known fingerprints match, leaving unknown provenance null.

### Retained Trial Identities

Harbor stores the family key in agent kwargs, matched by collection with resolved generation and environment settings against originating trials. Family aliases use recorded trial keys for reuse and tests-only regrading, keeping output identities and votes. Closed reports keep keys, labels, and fingerprints.

| Family                | Recorded family key         | Model and effort   | Condition   |
| --------------------- | --------------------------- | ------------------ | ----------- |
| Any                   | `<model-effort>`            | `<model-effort>`   | `default`   |
| `instructions-format` | `<model-effort>-nixos`      | `<model-effort>`   | `prompted`  |
| `coding-repo`         | `opus-5.5-claude-code-high` | `opus-5.5-high`    | `installed` |
| `coding-repo`         | `gpt-6.2-sol-codex-high`    | `gpt-6.2-sol-high` | `installed` |

The `instructions-format` prompted condition keeps `<model-effort>-nixos` storage keys for historical trial continuity and reads its prompt from [`families/instructions-format/prompts/claude-code.txt`](../../families/instructions-format/prompts/claude-code.txt).

### Model Swaps

Fingerprints hash catalog `model` and omit `route`, so route edits preserve pools and miss backend swaps. Collection flags a pool when responses report multiple models, or in case families when per-case input tokens differ by more than the larger of 2 tokens and 2% of the lower count.

Before adding trials, `bench run` sends one fixed synthetic canary through each pending system's `generate` binding, including installed-agent systems. Families sharing a recorded key and source generation fingerprint share one probe. `bench close` sends no probe.

- **Probe settings.** Probes keep route, API, effort, and resolved system prompt, using one Harbor attempt, no SDK retries, and at most 2,048 completion tokens including reasoning.
- **Baselines.** The first valid response with usage sets the baseline for that source generate identity and probe protocol. Changing instruction, resolved probe configuration, or completion allowance starts a new protocol. Records keep original system, source generate, and actual probe identities separate.
- **Gates.** A probe refuses the run if the reported model set changes or input tokens deviate from baseline beyond `max(2, baseline_input_tokens * 0.02)`. Errors, refusals, incomplete responses, or missing usage also refuse the run, record spend, set no baseline, and avoid a model-swap label.
- **Detection limits.** A gateway can mask either signal by echoing the requested name or applying a different tokenizer to the input. Same-tokenizer swaps with unchanged model names and providers that recognize probes can pass both checks.

## Harnesses

Case families default to `generate`, and task families inherit [`harness`](../guide/authoring.md#families), overridden by per-system `harness` and pinned `version` for installed agents. `bench check` and `bench run` reject unsupported combinations before starting.

| Harness          | Scope          | Constraints                                                                        | Loop and completion                                                                  |
| ---------------- | -------------- | ---------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `generate`       | Case (default) | Accepts `prompt`                                                                   | Exhaustion, refusal, or failure stays incomplete                                     |
| `terminus-2`     | Task           | Host JSON loop over container tmux, no `prompt`                                    | Harbor loop, context management, summarization, truncated-turn salvage or re-request |
| Installed agents | Task           | Claude Code requires Messages, Codex requires Responses. Neither accepts `prompt`. | Harbor native loop, context management, session logs, trajectory conversion          |

- **Environments.** Case families run on the host without containers, refusing commands and file transfers. Task families run in Docker, including `bench check`'s oracle and nop. `bench run` selects the environment from all family systems even with `--system`.
- **Installed overlay.** Any installed agent puts every trial in `InstalledDocker` with a Compose proxy overlay. Harbor preserves the task network policy and clears the overlay for a separate verifier.
- **Lock and reasoning.** Native agents check the installed Harbor version against the lock before reporting their generation version. No harness retries for quality. Thinking blocks, signatures, and reasoning items stay in private artifacts and conversation state, outside model-visible user text and public outputs.
- **Endpoints.** Clients use [endpoint variables](../guide/running.md#the-model-endpoint) and disable automatic redirects. `bench` strips `ANTHROPIC_CUSTOM_HEADERS` before Harbor starts, and native Messages refuses it when set. Real endpoint keys stay outside job `kwargs`, `env`, and `config.json`.
- **Accounting.** One boundary validates token counters across harnesses, leaving tokens and cost unknown when a required count is missing or invalid. A reported zero counts as zero. Native clients add no cache breakpoints.
- **Receipts.** Each inference request requires durable admission before network I/O and a confirmed terminal receipt before returning. Confirmed pre-header connection timeouts count toward the request cap, record a `not_dispatched` receipt, and contribute no response to [spend estimates](../guide/running.md#spend-and-budgets). Admissions without terminal receipts stay uncertain.
- **Installed agents.** The bench verifies executables against the vendor's SHA-256 and records the verified digest in trial metadata. Installation preserves the task image and network policy. Harbor starts with an explicit host-tool and endpoint-variable allowlist, excluding assistant credentials and native settings from the subprocess.
- **Trial proxy.** Each installed trial uses a temporary-token host proxy bound to host interfaces for `host.docker.internal`, the sole added allowed host. Containers receive only temporary credentials, and the proxy holds real endpoint keys and headers.
- **Proxy enforcement.** The proxy allows only the configured model and its API's inference paths, confirms terminal receipts before forwarding terminal events, and preserves admitted requests and known or unknown usage across later turn failures or timeouts.
- **Import paths.** Harbor writes agent and environment import paths to `config.json` for `harbor job resume`, so used import paths must never change.

## The Model Catalog

[`models.toml`](../../models.toml) defines each model as a top-level table keyed by its canonical model ID.

| Field               | Content                                                                                                                                                                    |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Table key           | Canonical model ID referenced by `systems.toml` and hashed into fingerprints                                                                                               |
| `vendor`            | Vendor ID shared with task `author_vendor` metadata                                                                                                                        |
| `apis`              | Supported APIs (`openai-chat-completions`, `openai-responses`, `anthropic-messages`)                                                                                       |
| `context_window`    | Configured context capacity in tokens                                                                                                                                      |
| `max_output_tokens` | Configured completion allowance in tokens, including reasoning                                                                                                             |
| `efforts`           | Optional list of supported reasoning efforts                                                                                                                               |
| `route`             | Optional serving model ID, defaulting to the table key (excluded from fingerprints)                                                                                        |
| `price`             | Optional USD per million tokens (`input`, `output`, `cache_read`, optional `cache_write`). Omitting prices or setting all base rates to zero reports the model as unpriced |

## Concurrency

- **Trial caps.** Systems sharing a route share one Harbor `concurrency_group`, capped at four concurrent trials. Case jobs run at most eight trials at once, and task jobs run at most four to accommodate agent and verifier containers.
- **Timeouts.** Rendered cases have a one-hour operational watchdog, and authored tasks use `[agent] timeout_sec`, with Harbor canceling the agent at the deadline. HTTP read timeouts are disabled, and connection, write, and pool timeouts stay finite.
- **Loops and retries.** Terminus runs its native completion loop with no family turn cutoff. Harbor and the SDKs disable automatic retries, and an uncertain admitted request blocks further paid execution until inspected.
