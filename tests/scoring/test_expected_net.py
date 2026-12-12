import pytest

from assistant_bench.scoring.expected_net import rate
from assistant_bench.scoring.ranking import Comparison


class TestRate:
    def test_scores_directional_preferences_and_joint_rejections_against_reference(
        self,
    ) -> None:
        comparisons: list[Comparison] = []
        for left, right in (('a', 'b'), ('b', 'c'), ('a', 'c')):
            comparisons.append(Comparison(left, right, 0.5, f'{left}-{right}-tie'))
            comparisons.append(
                Comparison(left, right, 0.5, f'{left}-{right}-bad', both_bad=True)
            )

        scores = rate(comparisons, 'a')

        assert scores == pytest.approx({'a': -0.5, 'b': -0.5, 'c': -0.5})

    def test_returns_empty_when_reference_has_no_directional_evidence(self) -> None:
        comparisons = [
            Comparison('a', 'b', 0.5, 'c0', both_bad=True),
            Comparison('a', 'b', 1.0, 'c1', weight=0.0),
        ]

        assert rate(comparisons, 'a') == {}
        assert rate([Comparison('b', 'c', 1.0, 'c0')], 'a') == {}

    def test_counts_rejections_from_an_unranked_opponent(self) -> None:
        comparisons = [
            Comparison('a', 'b', 0.5, 'c0'),
            Comparison('a', 'c', 0.5, 'c1', both_bad=True),
            Comparison('b', 'c', 0.5, 'c2', both_bad=True),
        ]

        scores = rate(comparisons, 'a')

        assert set(scores) == {'a', 'b'}
        assert all(-1 <= value < 0 for value in scores.values())

    def test_zero_rejections_still_require_a_supported_matchup(self) -> None:
        edges = [
            Comparison('a', 'b', 0.5, 'c0'),
            Comparison('b', 'c', 0.5, 'c1'),
            Comparison('a', 'c', 0.5, 'c2'),
        ]

        assert rate(edges[:2], 'a') == {'b': pytest.approx(0.0)}
        assert rate(edges, 'a') == pytest.approx({'a': 0.0, 'b': 0.0, 'c': 0.0})

    def test_does_not_extrapolate_a_joint_rejection_from_a_bipartite_field(
        self,
    ) -> None:
        comparisons = [
            Comparison('a', 'b', 0.5, 'c0'),
            Comparison('a', 'b', 0.5, 'c1', both_bad=True),
            Comparison('b', 'c', 0.5, 'c2'),
            Comparison('b', 'c', 0.5, 'c3', both_bad=True),
            Comparison('a', 'd', 0.5, 'c4', both_bad=True),
        ]

        scores = rate(comparisons, 'a')

        assert list(scores) == ['b']
        assert -1 < scores['b'] < 0
