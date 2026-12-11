# Systems

A runnable configuration combines the model and effort declared in [`systems.toml`](../../systems.toml) with the family's harness and optional system prompt. Its ID is `<family>/<model-effort>`. In documentation, issues, and PRs, name systems by their `<family>/<model-effort>` IDs and specify the condition where it matters, using recorded configuration keys when explaining historical identity. Serving routes stay in `models.toml` (bare model aliases by default, with an optional `route` override) and private records. When a family evaluates the same model and effort under several conditions, each condition has its own configuration and fingerprint. [Authoring](../guide/authoring.md#systems) describes how to declare them.

## Resolution

A system names an entry in [`models.toml`](../../models.toml) with `model`, which supplies its vendor, serving route (defaulting to the model key when `route` is omitted), optional prices, configured completion and context allowances, and effort rules. A model with `efforts` requires the system's `effort` to be one of those values, and a model without them rejects any effort. Every system sets its [display name](../guide/authoring.md#systems). A model without a `price` table, or priced at zero, reports as unpriced.

The catalog's `max_output_tokens` is the completion allowance the bench configures, including reasoning. The benchmark baseline selects high effort or its supported equivalent for every model, so every system runs at one configured level. Terminus uses the configured `context_window` minus `max_output_tokens` as its input limit, reserving completion space through Harbor's native context management.

`api` selects `openai-chat-completions` by default, `openai-responses`, or `anthropic-messages`. The catalog declares supported APIs in `apis` and supported efforts in `efforts`. An unsupported API or effort is rejected during resolution, and native Messages also requires the catalog model to declare `efforts`. Systems on native Messages use adaptive thinking, while GPT systems use Responses. Requests never substitute an effort or transport after a failure.

`prompt` resolves to text before anything hashes or sends it, reading a path relative to the family directory (such as `prompts/claude-code.txt`).

## Fingerprints

Each runnable system resolves to a canonical `GenerationSpec` that records only what shapes model, harness, and prompt behavior: its `harness`, canonical catalog `model`, generation `version`, and resolved `options`. Those options carry the resolved API, effort, and completion allowance, the SHA-256 `prompt_digest` of any resolved system prompt under `generate` (keeping raw prompt text out of public reports and specs), the context window as the input limit under `terminus-2`, the thinking mode of native Messages, and the pinned CLI version and configuration under installed agents. The generation version adds the generation protocol that `pyproject.toml`'s `[tool.assistant-bench]` declares, the locked Harbor version under `terminus-2` and installed agents, and the native protocol and API version of native Messages.

A system's fingerprint is the 16-character SHA-256 `pool_digest` derived from its canonical `GenerationSpec` JSON after removing any paths listed in `IGNORED_SPEC_PATHS`. Operational, routing, packaging, and metadata details stay outside `GenerationSpec` so they never invalidate a benchmark pool: the serving `route` (allowing pools to span route changes for the same model), scheduling fields (`n_concurrent`, `concurrency_group`), SDK versions, the table or storage key `name`, public labels (`display_name`), `vendor`, billing and `price` metadata, and `context_window` under harnesses that do not pass it (`generate` and `claude-code`). A task family binds its harness before building its spec, so a system has a distinct identity on case and task families.

Votes and scores pool only within one derived `pool_digest`. A catalog edit that leaves the canonical `GenerationSpec` unchanged, such as a `route` or `price` update, keeps its pool and reuses existing trials during collection. Collections, publications, sealed snapshots, and closed reports store each system's `GenerationSpec` alongside its derived digest so future changes to `IGNORED_SPEC_PATHS` can re-derive pool digests without compatibility maps.

In a task family, a configuration absent from the family's closed reports can keep its family key when its fingerprint changes. Its earlier trials stay in the archive. Their agent configuration carries the old fingerprint, so Harbor excludes them from reuse and regrading and collection excludes them from current outputs. After a report freezes the current fingerprint, the configuration can continue under that fingerprint while older trials remain archived. For voted families, [official publication](arena.md#publication-and-closing) also checks the evidence in both voting stores before the changed fingerprint can serve under that key.

The [fingerprint check](../conventions/ci.md#checks), `bench fingerprints`, compares each runnable configuration with the fingerprint that a closed report froze under the same family key. A mismatch fails the check. A report that recorded no fingerprint for an entrant leaves the check nothing to compare. [`fingerprints.json`](../../fingerprints.json) records each runnable configuration's fingerprint, and a test fails when the manifest is stale.

A local `bench run` refuses the same mismatch before Harbor starts, even when the system has no trials yet. When retained trials carry a different fingerprint, it also requires a new name for systems in case families and for task systems whose closed reports name them without a fingerprint.

[Reports](reports.md#frozen-identity) owns frozen public identities. A retired system can carry its latest prior identity into a new report only when known fingerprints match. Unknown provenance remains null and cannot prove retired continuity.

### Retained Trial Identities

Harbor records a configuration's family key in the agent kwargs. Collection matches that key and the resolved generation and environment settings against the originating trial. A family alias uses the key already recorded by its trials, so both reuse and tests-only regrading can match those trials. Regrades keep the originating output identity and its votes. Closed reports keep their keys, labels and fingerprints.

| Family                | Recorded family key         | Model and effort   | Condition   |
| --------------------- | --------------------------- | ------------------ | ----------- |
| Any                   | `<model-effort>`            | `<model-effort>`   | `default`   |
| `instructions-format` | `<model-effort>-nixos`      | `<model-effort>`   | `prompted`  |
| `coding-repo`         | `opus-5.5-claude-code-high` | `opus-5.5-high`    | `installed` |
| `coding-repo`         | `gpt-6.2-sol-codex-high`    | `gpt-6.2-sol-high` | `installed` |

The `instructions-format` prompted condition keeps its recorded `<model-effort>-nixos` storage keys for historical trial continuity, while reading its prompt from [`families/instructions-format/prompts/claude-code.txt`](../../families/instructions-format/prompts/claude-code.txt).

### Model Swaps

A fingerprint hashes a system's catalog model rather than its serving route, so it neither invalidates a pool on a route switch nor sees an endpoint that serves another model behind a route. Collection therefore checks each pool, the outputs of one system under one fingerprint, for two signals. A pool conflicts when its responses report more than one model, or, in a case family, when its outputs of one case differ by more than the larger of 2 input tokens and 2% of the lower count, a margin that a one-token jitter stays within and another tokenizer exceeds on most cases. Neither signal proves which model answered. A gateway that echoes the requested name hides a backend swap from the model field, and one that recounts tokens with its own tokenizer hides it from the token count. A swap within one tokenizer family, such as a quantized checkpoint or a smaller sibling, passes both signals unless the reported model changes, and so does a provider that recognizes the bench's requests.

Before adding trials, `bench run` sends one fixed synthetic canary through each pending system's `generate` binding. Families share a probe when they use the same recorded key and source generation fingerprint. The probe preserves the route, API, effort and resolved system prompt, including for systems normally run through an installed agent. It has one Harbor attempt, no SDK retries, and at most 2,048 completion tokens including reasoning. Its first successful response with valid usage establishes the baseline for that source generate identity and probe protocol. A changed instruction, resolved probe configuration or completion allowance starts another protocol. Each record keeps the original system identity, the source generate identity and the actual probe identity separately.

A successful probe refuses the whole run when its reported model set changes or its input count differs from its baseline by more than `max(2, baseline_input_tokens * 0.02)`. An error, refusal, incomplete response or missing usage also refuses the run, remains recorded with its spend, and cannot establish a baseline or be labeled a model swap. These probes share the pool checks' limits above. `bench close` sends no probe.

## Harnesses

Case families use a host environment that starts no container and refuses commands and file transfers. Task families run in Docker, including `bench check`'s oracle and nop. For `bench run`, the harnesses of all systems in the family determine the environment, even when `--system` selects a subset. If any system uses an installed agent, every trial shares the `InstalledDocker` environment and its Compose overlay for proxy access. The overlay preserves the task's network policy, and Harbor clears it for a separate verifier.

Systems without an explicit harness run as `generate` in case families and inherit a task family's [`harness`](../guide/authoring.md#families). An installed agent's per-system `harness` and pinned `version` override that default. Claude Code requires native Messages, and Codex requires Responses. Both require task families. Only `generate` accepts a system prompt, and `bench check` and `bench run` refuse unsupported combinations before a job starts.

`terminus-2` is Harbor's terminal agent: it sends its JSON protocol to the model from the host and drives the container's shell through tmux, which its task images install. Its generation version combines the bench's declared generation protocol with the locked Harbor version, since Harbor supplies its prompt and loop. `generate` uses only the bench's generation protocol. Resolved systems capture those versions, and each native agent reports the same version after checking that the installed Harbor matches the lock. A Harbor upgrade changes Terminus fingerprints while unrelated grading or tooling changes preserve the single-call protocol.

Clients use the [endpoint variables](../guide/running.md#the-model-endpoint) and disable automatic redirects. `bench` removes `ANTHROPIC_CUSTOM_HEADERS` before Harbor starts, since an assistant shell's headers could reach the Anthropic SDK. Native Messages refuses that variable when set. The key never enters a job's `kwargs`, `env`, or `config.json`.

A single-call response that exhausts its allowance, refuses, or fails remains an incomplete attempt, while Terminus keeps Harbor's output-length handling, which salvages or re-requests a truncated turn. Neither harness retries for quality. Thinking blocks, signatures, and reasoning items stay in private artifacts and conversation state, outside model-visible user text and public outputs. Harbor owns the terminal command loop, its context management, and summarization.

Every harness validates reported token counters through one accounting boundary, so an invalid or missing required count leaves tokens and cost unknown, while a reported zero stays zero. Each inference request needs a durable admission before network I/O and a confirmed terminal receipt before its result returns. When the transport confirms a connection timeout before inference headers could be sent, the admission still counts toward the run's request cap. Its `not_dispatched` receipt contributes no response to [spend estimates](../guide/running.md#spend-and-budgets). An admitted request without a terminal receipt stays uncertain. The native clients add no cache breakpoints.

Installed agents use Harbor's native command loop, context management, session logs and trajectory conversion. Their pinned CLI release and generation options enter the fingerprint with the locked Harbor version. Executables are verified against the vendor's published SHA-256, recorded in trial metadata, and installed without changing the task image or its network access.

Each installed trial uses a host proxy authenticated by a temporary token. The proxy holds the real endpoint key and headers, accepts only the configured model and its API's inference paths, and confirms terminal receipts before forwarding terminal events. It preserves admitted requests and their known or unknown usage when a later turn fails or times out. The container receives only the temporary proxy credentials. The proxy listens on the host's network interfaces so Docker can reach it through `host.docker.internal`, which is the trial's only added allowed host. Harbor starts with an explicit host-tool and endpoint-variable allowlist, keeping assistant credentials and native settings outside the subprocess.

Harbor records each trial's agent and environment import paths in the job's `config.json`, and `harbor job resume` imports them from there, so an import path must never change once a job uses it.

## The Model Catalog

[`models.toml`](../../models.toml) defines each available model as one top-level table keyed by its canonical model ID:

| Field               | Content                                                                                                                                         |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Table key           | The canonical model ID referenced by `systems.toml` and hashed into fingerprints                                                                |
| `vendor`            | The model's vendor ID, shared with task `author_vendor` metadata                                                                                |
| `apis`              | Supported APIs (`openai-chat-completions`, `openai-responses`, `anthropic-messages`)                                                            |
| `context_window`    | Configured context capacity in tokens                                                                                                           |
| `max_output_tokens` | Configured completion allowance in tokens, including reasoning                                                                                  |
| `efforts`           | Optional list of supported reasoning efforts. When omitted, the model accepts no effort                                                         |
| `route`             | Optional serving model ID sent to the endpoint, defaulting to the bare model key when omitted (excluded from fingerprints)                      |
| `price`             | Optional USD per million tokens table (`input`, `output`, `cache_read`, and optional `cache_write`). Omitted or zero entries report as unpriced |

## Concurrency

Systems sharing a route share one Harbor `concurrency_group`, which caps that route at four trials at a time. A case family's job runs at most eight trials at once and a task family's job four, since each task trial can hold an agent and a verifier container.

A rendered case has a one-hour operational watchdog, while authored tasks keep their `[agent] timeout_sec`. Harbor cancels the agent at that deadline. HTTP read timeouts are disabled, while connection, write, and pool timeouts remain finite. Terminus uses its native completion loop without a family turn cutoff. Harbor and the SDKs disable automatic retries. An uncertain admitted request blocks further paid execution until inspected.
