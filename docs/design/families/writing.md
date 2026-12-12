# Writing

`writing-zh` and `writing-en` evaluate Chinese and English prose generated from the prompt alone, with no system prompt, ranked through blind pairwise voting. Both share categories and sourcing. Gate settings vary by language.

## What the Cases Measure

Most prompts ask writers to use only the supplied material so voters judge fidelity, register, and structure on equal facts, often with built-in conflicts or traps. Open prompts fix audience, structure, or length bands. Checklists specify every requirement the reply must satisfy or reconcile.

Optional defect tags describe each output without changing vote weight. The family configuration sets their order. Fictional invention is allowed unless it contradicts supplied material or presents invented evidence as fact.

## Case Sourcing

Each family holds 59 cases, split into 42 synthetic cases in `cases.toml` and 17 synthetic `held-out` cases (about 30%) in the private repository to prevent overfitting. Real-task `transcript` cases also stay in the private repository per [Data](../../conventions/data.md#data-classes), and any committed derivative keeps only the scenario pattern.

Gemini 4 Argon (`gemini-4-argon-high`) drafts committed and held-out instructions from structured briefs. A reviewer model fixes only factual errors, broken traps, and Markdown defects.

Chinese cases use Chinese prose while preserving code, paths, and commands verbatim. Code-comment cases in `writing-zh` require Chinese comments.

## Gates

Collection checks each error-free trial output and records failures in `gate_failures`. Length bounds catch near-empty and runaway outputs outside the requested length bands.

| Gate        | Fails when                                                            | Setting                          |
| ----------- | --------------------------------------------------------------------- | -------------------------------- |
| `empty`     | Output is blank, in which case only `truncated` also runs             | Always on                        |
| `truncated` | Endpoint finish reason is missing or not `stop`                       | Always on                        |
| `length`    | Stripped character count falls below `min_chars` or above `max_chars` | `[gates] min_chars`, `max_chars` |
| `language`  | Dominant prose language differs from `language`                       | `language`                       |
| `script`    | Output contains Traditional-only characters absent from the prompt    | `[gates] script = "hans"`        |

The `language` gate compares Han characters against Latin words across visible prose and code comments, ignoring code, URLs, and markup. Ties, including outputs with neither, pass.

The `script` gate checks individual characters using zhon's CC-CEDICT sets. A character fails only when it is strictly Traditional and absent from the prompt, so a reply can quote a Traditional name from the prompt. Shared characters valid in both scripts never fail, meaning Traditional text built solely from shared characters is not caught.

## Gate Verdicts

The arena reads `gate_failures` from each output in a sealed D1 collection generation per [Data](../../conventions/data.md#the-data-directory).

| `gate_failures` | Meaning                                                                     |
| --------------- | --------------------------------------------------------------------------- |
| `[]`            | Passed all gates and eligible for approved public comparisons               |
| Gate names      | Automatic loss in every pair, or both-bad when both outputs fail            |
| `null`          | A case trial errored, the task was ungraded, or the scorer defines no gates |
