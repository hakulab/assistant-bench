# Authoring

Run `uv run bench check <family>` after every edit. Have new or edited cases and tasks reviewed before any paid run over them, even when the run's budget is already approved.

## Families

Each `families/<id>/` directory defines one leaderboard with `family.toml` and either `cases.toml` (rendered into one Harbor task per case) or `tasks/` (Harbor task directories run as-is). The [family model](../../src/assistant_bench/families.py) lists all accepted fields and defaults.

```toml
scorer = "votes"
display_name = "Smoke Test · Text"
systems = ["opus-5.5-high", "deepseek-v4.1-flash-1017-high"]
reference = "deepseek-v4.1-flash-1017-high"
samples = 1
categories = ["message"]
```

| Scorer     | Source and roster                                        | Scoring and rendering                                                                                                                                                                                                                  |
| ---------- | -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `votes`    | Cases or tasks, `systems`, listed `reference`            | Blind comparisons estimating overall and category [expected net points](../design/ranking.md#expected-net-points) against `reference`. Cases use text or `render = "html"`. Tasks require `render = "diff"` against `environment/app/` |
| `tests`    | Tasks, `systems`                                         | Task rewards                                                                                                                                                                                                                           |
| `checkers` | Cases only (`samples = 1`), `pairs` instead of `systems` | Deterministic format checks using each case's language                                                                                                                                                                                 |

Public families need a declared `aspect` and an aspect-prefixed ID. Full names (`display_name` when the family has no aspect) must be unique. `public` lists results on the site, while `public_voting` separately permits [production voting](../design/arena.md#publication-and-closing).

Raising `samples` runs only added attempts, and changing a task family's default harness replaces affected trials ([Running](running.md#spend-and-budgets) covers budget admission). Order `categories` for boards (report IDs map to site glossary labels) and `defects` for display (omit to hide tagging). [Writing](../design/families/writing.md#gates) defines optional language, length, and script gates.

`render = "html"` replies must be one self-contained document, bare or inside one complete HTML fence without surrounding prose, with explicit `doctype`, `html`, `head`, and `body` boundaries. Collection keeps extracted bytes and records no text length.

Use inline CSS, `data:` URI images or fonts, native controls, static SVG, and CSS animation. Omit JavaScript, external resources, form submission, persistence, resource hints, meta refresh or DNS-prefetch-enabling metadata, `<base>`, SVG animation elements, and navigation outside document fragments.

Checker `pairs` entries use `{ bare = "<system>", prompted = "<system>" }` in bare-then-prompted order, with unique system keys covering every `system_aliases` entry. The `bare` system omits a system prompt and `prompted` sets one, while model, API, effort, context, completion limit, harness, and generation version must match.

## Cases

Add `[[cases]]` entries in `cases.toml` (`cases = []` if empty). Writing cases follow the [drafting and sourcing policy](../design/families/writing.md#case-sourcing).

```toml
[[cases]]
id = "greeting"
category = "message"
source = "synthetic"
instruction = '''
Write a one-sentence greeting for a new contributor to an open-source project.
'''
checklist = ["One sentence"]
```

| Field            | Rules                                                                                                                                                                                                                                                                                |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `id`             | Scenario slug (lowercase letters, digits, hyphens), unique across public and private cases. Omit language and category so moving categories avoids a new Harbor task name and full rerun. Editing `instruction` keeps the ID and [reruns](../design/architecture.md#reruns) the case |
| `category`       | One of the family's `categories` (prevents held-out cases from introducing new names). Labels come from the glossary, descriptions from [`design/families/`](../design/families/)                                                                                                    |
| `source`         | `synthetic` or `public` here. Put `transcript` and `held-out` cases in `cases/<family>.toml` in the private data repository, read at a pinned revision ([Data](../conventions/data.md#data-classes))                                                                                 |
| `instruction`    | Markdown prompt in a `'''` multi-line literal string (opening newline, closing `'''` alone) for raw bytes, no escapes, and one trailing newline. Follow repo Markdown rules and fence line-sensitive material like transcripts                                                       |
| `checklist`      | Optional voter cues ("What to check"), hidden from models                                                                                                                                                                                                                            |
| `[cases.checks]` | Checker cases only. Sets language, prose or directory-tree kind, format rules, exact quoted-input exemptions, coverage targets (subset only, unchanged applicability), and forbidden-marker substring. Edits re-collect verdicts without regenerating responses                      |

## Tasks

Each `tasks/<task>/` directory is a Harbor task whose name is its ID, unique across public and private tasks. Match [`families/smoke/tasks/echo/`](../../families/smoke/tasks/echo/) with `task.toml` (`[task] name = "<family>/<task>"`, semantic `version`), `instruction.md`, `environment/Dockerfile` (must include `bash`, see [Harbor](../research/harbor.md#quirks-of-the-pinned-release)), `solution/solve.sh`, and `tests/test.sh` (writes reward to `/logs/verifier/reward.txt`).

In `[metadata]`, choose a `category` from the family and a `source` from the [data classes](../conventions/data.md#data-classes). Families listing `systems` also require `author` (free-form model label) and `author_vendor` (vendor ID from [`models.toml`](../../models.toml)), kept fixed after retirement. Place private tasks under `cases/<family>/` in the private data repository, mark them `held-out` or `transcript`, and run `uv run bench check --private`.

Declare explicit CPU, memory, and agent timeout limits with networking disabled in both the agent and verifier phases. The verifier runs in a separate container from the same image and receives `/app` (with no per-step overrides or separate verifier image). `bench check` verifies these limits, an `oracle` reward of 1, and a `nop` reward of 0.

Bump `[task] version` on every post-run edit (`bench check` and `bench run` flag stale versions before Harbor aborts).

| Change                                                         | Bump  | Earlier trials                      |
| -------------------------------------------------------------- | ----- | ----------------------------------- |
| `solution/` or other non-trial files                           | Patch | Reused                              |
| `tests/` only                                                  | Minor | Regraded from `/app`, no model call |
| `instruction.md`, `environment/`, or other agent-visible files | Major | Rerun on every system               |

Arena votes keep counting against shown outputs ([Publication and closing](../design/arena.md#publication-and-closing)). Deleting a task directory retires it from collection.

## Systems

Declare each model and effort once in [`systems.toml`](../../systems.toml), keying by public model and effort (include a snapshot like `deepseek-v4.1-flash-1017-high` when a model spans snapshots).

| Key            | Meaning                                                                                                                      |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `model`        | [`models.toml`](../../models.toml) entry supplying vendor, capacities, prices, and serving route (excluded from fingerprint) |
| `api`          | Catalog-supported `openai-chat-completions` (default), `openai-responses`, or `anthropic-messages`                           |
| `effort`       | Listed value when model declares `efforts`, omitted otherwise                                                                |
| `display_name` | Unique default-condition label                                                                                               |

List global keys in `systems` or `pairs` for the default condition. To add a condition or re-key one family after a fingerprint move, declare `[system_aliases."<key>"]` in `family.toml` and list that family key instead.

```toml
[system_aliases."opus-5.5-high-nixos"]
model_effort = "opus-5.5-high"
condition = "prompted"
prompt = "prompts/claude-code.txt"
display_name = "Claude Opus 5.5 · High · Instructions"
```

Default and aliased configs share `<family>/<model-effort>` identity (here `instructions-format/opus-5.5-high`). Each `condition` needs a unique name under that ID (`default` is reserved for configs without `prompt` or `harness`), a distinct `display_name`, and a distinct fingerprint among that system's conditions in the family.

Aliases may set `prompt` (family-relative text path for `generate`), `harness` plus pinned `version` in task families (mutually exclusive with `prompt`), or a catalog-supported `api`. Claude Code needs `anthropic-messages` and Codex needs `openai-responses`. The task image must supply the libraries the vendor's Linux executable needs, and the host must reach public vendor release downloads.

The family key identifies configs in Harbor trials, collected outputs, and closed reports. Changing it reruns trials even with an unchanged fingerprint ([historical mappings](../design/systems.md#retained-trial-identities)).

When fingerprints move, update affected configs in order.

1. Run `uv run bench fingerprints` to list changed systems frozen in closed reports, and note any system `bench run` flags for retained-trial drift.
2. Assign a new family key and distinct `display_name` where [Systems](../design/systems.md#fingerprints) requires it. Unreported task configs may keep their key and start fresh trials after checking official voting publications for ballots.
3. Replace changed keys in affected `systems`, `reference`, and `pairs` (a replacement `reference` with no preference comparisons leaves the board unranked).
4. Keep old entries while unaffected families still list them under matching fingerprints, then remove unused ones without deleting retained trials, closed reports, or task authorship.
5. Run `uv run pytest tests/test_repository.py -k manifest --update-fixtures` to update `fingerprints.json`, then verify with `uv run bench fingerprints`.
