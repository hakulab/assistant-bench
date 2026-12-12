# Reports

Reports publish a closed round's aggregates under recorded configuration keys separating conditions per system ID ([Systems](systems.md#retained-trial-identities)). [`report.py`](../../src/assistant_bench/report.py) defines the strict Pydantic schema mirrored in Zod with shared fixtures ([Testing](../conventions/testing.md#cross-checks-and-the-report-fixture)). Prettier skips generated reports and fixtures.

## Closing a Round

`uv run bench close <family>` writes `reports/<family>/<round>.json` using the UTC date and updates same-day reports.

- **Voted closure** seals available production and private vote cuts in private D1, counts ballots against original publications, and measures active cuts' pinned generations.
- **Snapshot replay** (`--snapshot <id>`) reproduces an immutable snapshot at its recorded closing time without current family, case, or catalog state.
- **Test-scored closure** aggregates a collected generation with pinned sources.

Voted closure requires eligible votes or settled comparisons, allowing zero votes and voters on fully settled rounds. Multiple fingerprints per system ID or malformed prior reports fail closure.

## Frozen Identity

Each round freezes system labels, output fingerprints (`null` if unknown), and optional canonical `GenerationSpec` with any system prompt stored as its SHA-256 `prompt_digest`, independent of the live catalog.

| Family      | Frozen identity source                                                          |
| ----------- | ------------------------------------------------------------------------------- |
| Voted       | Closing cut's publication (labels, specs, fingerprints, reference)              |
| Test-scored | Collection-frozen catalog (labels, specs) and generation outputs (fingerprints) |

A known pool digest (from the recorded `GenerationSpec` when present) must match prior rounds under the same ID. Display names may change between rounds.

## Results

[`report.py`](../../src/assistant_bench/report.py) defines scorer aggregates, and grader revisions track checks independently of generation fingerprints. Head-to-head rows hold raw `wins`, `losses`, `ties`, and `both_bad`. Expected-net `win_rate` gives ties half credit and double losses zero ([Ranking](ranking.md)).

| Metric                                                         | Denominator                                         | Rule                                                                                                                           |
| -------------------------------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Cost, latency, tokens                                          | Error-free completed outputs                        | Null if any omits the metric                                                                                                   |
| `cost_gap`                                                     | Error-free completed outputs when mean cost is null | `unpriced` if known usage lacks price, `unreported` if only missing-usage outputs lack cost, null with zero completed outputs  |
| Gate-failure rates                                             | Outputs with a verdict                              | Includes errored task agents whose tests ran                                                                                   |
| Defect tags                                                    | Choices on the tagged output                        | Once per choice                                                                                                                |
| Votes [pass rate](ranking.md#test-pass-rates) and 95% interval | All trials of the system, grouped by task           | `null` when the system has no known test rewards. Otherwise, missing rewards count as failures and each task has equal weight. |

## Publication Boundaries

The published report omits case IDs, instructions, outputs, routes, request IDs, and sessions. See [Architecture](architecture.md#families-and-scorers) to add a scorer.
