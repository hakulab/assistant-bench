# Ranking

Votes families rank by expected net points. Tests and checkers families rank by [pass rates](#test-pass-rates).

Checkers cases pass only when every applicable rule passes, with no partial credit. Cases share the task pass-rate interval and leader test, while per-rule rates retain their applicable case and response denominators.

Bare-versus-prompted comparisons report the mean paired case-score difference and a descriptive 95% SciPy paired percentile bootstrap interval, omitted for one case or constant paired differences.

Every eligible [vote](arena.md#publication-and-closing) counts once against its original publication. Settled output pairs carry weight `1 / (samples_a * samples_b)` on their case. Reports freeze the method and reference, record uncounted votes in `dropped_votes`, and pool only compatible configurations ([Systems](systems.md#fingerprints)).

## Expected Net Points

| Outcome      | Points  | Settled output rule       |
| ------------ | ------- | ------------------------- |
| Win          | +1      | Passing beats failing     |
| Loss         | -1      | Failing loses to passing  |
| Ordinary tie | 0       | Identical passing outputs |
| Both bad     | -1 each | Both fail                 |

The Bradley-Terry fit counts ordinary ties as half a win and excludes both-bad rows. It adjusts for a left-pane advantage when identifiable and omits that effect from predictions. A second logistic fit models joint rejection with additive system effects over reference-connected outcomes. Both apply a 0.01 L2 penalty to system coefficients.

The public score against the frozen reference equals `P(win) - P(loss) - P(both bad)`, shown per 100 comparisons. Categories refit against the same reference.

Scoring a system requires a preference path to the reference and an identifiable joint rejection estimate whose observed pairs span the target contrast. Zero observed joint rejections yield rejection probability 0 on identified matchups. All published points are preliminary without case-level intervals or leader decisions.

## Test Pass Rates

[Reports](reports.md#results) defines the completeness rules for cost, token and latency aggregates.

Tasks are the sampling unit, with repeated trials clustered within each task. A trial passes at test reward 1, even after an agent error when Harbor runs the verifier, and fails if tests never run.

A round closes only when every system has `samples` trials on every current task. Pass rate is the mean across tasks of each task's passing share, computed per category over its tasks.

### Interval

The 95% interval uses Clopper-Pearson ([Clopper and Pearson, 1934](https://doi.org/10.1093/biomet/26.4.404)) with the task count as sample size and `mean * tasks` as successes. With one trial per task, this is the exact binomial interval and has at least 95% coverage.

With repeated trials, the pass count can be fractional. A Bernoulli variable maximizes variance among task shares in [0, 1] with the same mean (Bhatia-Davis inequality). Coverage reached at least 96% in simulations of 3 to 30 tasks and 1 to 5 trials per task, with true pass rates of 0.3 to 0.99 and four levels of task difficulty dispersion.

Small samples can make approximate intervals too narrow. Wilson undercovers near 0 and 1 ([Brown, Cai, and DasGupta, 2001](https://doi.org/10.1214/ss/1009213286)), and normal and bootstrap intervals can be too narrow for small samples of independent questions ([Bowyer, Aitchison, and Ivanova, 2025](https://arxiv.org/abs/2503.01747)). A task bootstrap collapses when every task passes, and a trial-level interval treats repeated trials as independent.

### pass^k

When `samples = k`, `pass^k` is the share of tasks whose `k` trials all pass ([Yao et al., 2024](https://arxiv.org/abs/2406.12045)). It is `null` when `k = 1`.

### Leader Decision

The leader has the highest pass rate. An exact two-sided sign test ([Dixon and Mood, 1946](https://doi.org/10.1080/01621459.1946.10501898)) at the 5% level compares it against each other system, placing systems with no significant difference from the leader in `tied`.

The test counts which system has the higher pass share on each shared task, dropping ties. It assumes independent tasks and reduces to the exact McNemar test at one trial per task.

Each comparison is an unadjusted 5% test. An empty `tied` list means every test rejected. The 5% joint claim applies to a leader named in advance, while the board selects the highest observed rate.
