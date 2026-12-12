# Harbor

[Harbor](https://github.com/harbor-framework/harbor) runs agents on containerized tasks, verifies outputs, and records trials. The bench pins one release in `pyproject.toml` and builds configs from Harbor's Pydantic models.

## Quirks of the Pinned Release

### Tasks and Reuse

- Tasks without tests load only with the verifier disabled. Tasks without `environment/` still load via `TaskConfig(path=...)` because only directory scans check for it and only Docker needs an image or Dockerfile.
- Harbor's diff reuse requires a semantic task version and matching non-task inputs, including `JobConfig.environment` and the full agent config. Changing `JobConfig.environment` reruns every trial.
- To enable route-only reuse, the bench adapts `model_name` and `concurrency_group` in a disposable source lock when all remaining agent fields match (see [Architecture](../design/architecture.md#reruns)). Changing the `system` kwarg still reruns that system.
- Each trial's `lock.json` records the `sha256:` digest of `Packager.compute_content_hash` over the task files. Matching versions with different digests abort the job, which a Harbor upgrade can trigger by changing a `task.toml` default.
- Harbor picks reuse, regrade, or rerun by [bump level](../guide/authoring.md#tasks). Versions differing only in pre-release or build metadata rerun as unsupported change levels.

| Case                                 | Harbor outcome                                                                                              |
| ------------------------------------ | ----------------------------------------------------------------------------------------------------------- |
| Reused trial                         | Skipped in place inside its source job                                                                      |
| Regrade                              | New trial (`config.source_trial`) from error-free rewarded source logs, context, and dereferenced artifacts |
| Repeated regrade                     | Prefers original trial while its job remains, even regrading twice when `samples` rises                     |
| Errored source                       | Reruns in the new job while the failed trial stays in its source                                            |
| `AgentTimeoutError` or non-zero exit | Records error, then still collects artifacts and verifies, leaving both error and reward                    |
| Retry                                | Deletes failed attempt directories, keeping only the final attempt                                          |
| `harbor job resume`                  | Replays saved `config.json` under current code, keeping a `Generate` trial's original prompt                |

### Execution and Isolation

- Task and verifier scripts run through `bash`, so images without it (like Alpine) fail with exit code 127.
- Trials read logs and artifacts in place when a bind mount maps their environment path to the expected host path. Harbor downloads other entries and ignores failed transfers after logging them.
- `record_terminal_session` defaults on and requires installing asciinema. The bench disables recording for offline trials.
- Job `config.json` files store agent `kwargs` and `env` in plain text.

### Metadata and Transports

- `AgentContext.n_input_tokens` already includes `n_cache_tokens`.
- `terminus-2` stops only after two `task_complete: true` replies, requiring at least two model calls per completed trial.
- `terminus-2` adds Anthropic `cache_control` blocks when the model name contains `anthropic` or `claude`, so OpenAI-compatible routes for those models must accept them.
- Both `llm_kwargs` and `llm_call_kwargs` reach every LiteLLM call.
- The native client hooks a private Terminus method, so upgrades require [real Harbor trials](../conventions/python.md).

| Inherited variable                  | Reason `bench` sets it                             |
| ----------------------------------- | -------------------------------------------------- |
| `HARBOR_TELEMETRY`                  | Only source Harbor reads for telemetry consent     |
| `LITELLM_MODE=PRODUCTION`           | Stops LiteLLM from loading a parent `.env`         |
| `LITELLM_LOCAL_MODEL_COST_MAP=true` | Stops LiteLLM import from downloading its cost map |
