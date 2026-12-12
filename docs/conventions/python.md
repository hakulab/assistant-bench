# Python

## Architecture

- Follow the [module map](../design/architecture.md#module-map) and [import layers](../design/architecture.md#import-layers).
- Build Harbor inputs and results on Harbor's models so schema changes fail validation, and use `BaseAgent`, `AgentContext`, and the logs directory where possible. Private overrides and `HostEnvironment`'s `BaseEnvironment` require real Harbor trials on upgrades.
- Native adapters preserve SDK conversation items across summaries and read original usage counters. A semantic failure on an accepted request is terminal, so `NativeCompletionError` must never regenerate the response.
- Model bench-owned inputs with Pydantic (`extra='forbid'`), and freeze private run state and records in `state.py`.
- Build SQLite and D1 queries with SQLAlchemy Core through `database.py` against the table metadata in `schema.py`. Verify migration parity with [test_schema.py](../../tests/test_schema.py).
- Branch on scorer settings with `match` ending in `case _: assert_never(...)` so mypy flags missed scorers.
- Access the data directory only through `paths.data_dir()`.

## Errors

- Raise `messages.InputError` for fixable input, naming the item and accepted values. Use `error_lines` for author validation errors and `ValueError` in Pydantic validators.
- Let `InputError` and `D1Error` reach the root handler to print without tracebacks and exit 1, and let HTTP and Harbor errors propagate onto the trial. `PYTHONDEVMODE=1` exposes tracebacks behind handled errors.
- Write CLI messages as complete sentences with an initial capital and a final period. Put names, files, and commands in backticks.

## Modules

- Import same-named Harbor models through their modules so each name identifies its schema.
- When cohesive declaration groups need navigation, write a short title comment between two ASCII hyphen rules ending at column 100 with matching indentation and `#` prefix. Keep module purpose in the docstring.

## Dependencies

- Follow strict typing in [Development](development.md#dev-shell) and fix diagnostics at the underlying first-party contract.
- Pin Harbor to an exact release because it ships daily dev builds. Prefer packages already in Harbor's tree, and give each other dependency a lower bound at its first locked version.
- Put partial stubs for untyped dependencies in dev-only `typings/`, limited to used APIs.
