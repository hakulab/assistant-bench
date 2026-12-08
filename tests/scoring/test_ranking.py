from collections.abc import Generator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from scipy import optimize
from statsmodels.discrete.discrete_model import Logit

from assistant_bench.scoring import ranking
from assistant_bench.scoring.ranking import Comparison, Matchups, fit
from support import simulate


class TestMatchups:
    class TestBuild:
        def test_indexes_systems_by_name(self) -> None:
            matchups = Matchups.build(
                [
                    Comparison('small', 'large', 1.0, 'b'),
                    Comparison('large', 'medium', 0.5, 'a'),
                    Comparison('medium', 'small', 0.0, 'b'),
                ]
            )

            assert matchups.systems == ('large', 'medium', 'small')
            assert matchups.left.tolist() == [2, 0, 1]
            assert matchups.right.tolist() == [0, 1, 2]
            assert matchups.score.tolist() == [1.0, 0.5, 0.0]

    class TestComponent:
        def test_keeps_the_systems_and_rows_connected_to_a_system(self) -> None:
            matchups = Matchups.build(
                [
                    Comparison('a', 'b', 1.0, 'x'),
                    Comparison('c', 'd', 0.0, 'y'),
                    Comparison('b', 'a', 0.5, 'z', sided=False),
                ]
            )

            connected = matchups.component('b')

            assert connected.systems == ('a', 'b')
            assert connected.left.tolist() == [0, 1]
            assert connected.right.tolist() == [1, 0]
            assert connected.score.tolist() == [1.0, 0.5]
            assert connected.sided.tolist() == [1.0, 0.0]

    class TestRoot:
        @pytest.mark.parametrize(
            ('comparisons', 'order', 'root'),
            [
                (
                    [('c', 'a', True), ('c', 'b', True)] * 2 + [('a', 'b', True)],
                    ['a', 'b', 'c'],
                    'c',
                ),
                ([('x', 'y', True)], ['y', 'x'], 'y'),
                ([('y', 'x', True)], [], 'x'),
                (
                    [('a', 'b', True), ('a', 'c', True)] + [('b', 'c', False)] * 5,
                    ['b', 'c', 'a'],
                    'a',
                ),
            ],
            ids=['most-voted', 'order-breaks-a-tie', 'name-breaks-a-tie', 'votes-only'],
        )
        def test_roots_at_the_most_voted_system(
            self,
            comparisons: list[tuple[str, str, bool]],
            order: list[str],
            root: str,
        ) -> None:
            matchups = Matchups.build(
                [
                    Comparison(left, right, 1.0, 'c', 1.0 if sided else 0.25, sided)
                    for left, right, sided in comparisons
                ]
            )

            chosen = matchups.root(order)

            assert chosen == root


class TestFit:
    def test_matches_a_fractional_logit_from_statsmodels(self) -> None:
        comparisons = simulate(3000)
        matchups = Matchups.build(comparisons)
        covariate = np.random.default_rng(1).normal(size=len(comparisons))

        result = fit(matchups, covariate)

        k = len(matchups.systems)
        design = np.zeros((len(comparisons), k))
        design[np.arange(len(comparisons)), matchups.left] = 1
        design[np.arange(len(comparisons)), matchups.right] = -1
        exog = np.column_stack([design[:, 1:], np.ones(len(comparisons)), covariate])
        reference = Logit(matchups.score, exog).fit(disp=False).params
        gaps = result.strength[1:] - result.strength[0]
        assert gaps == pytest.approx(reference[: k - 1], abs=2e-3)
        assert result.position == pytest.approx(reference[k - 1], abs=2e-3)
        assert result.covariate == pytest.approx(reference[k], abs=2e-3)

    def test_leaves_settled_rows_out_of_the_position_term(self) -> None:
        votes = simulate(600)
        settled = [
            Comparison(left, right, 0.5, f'settled-{i}', sided=False)
            for i, (left, right) in enumerate(
                [('large', 'medium'), ('medium', 'small'), ('small', 'large')] * 80
            )
        ]

        alone, beside = (
            fit(Matchups.build(comparisons)) for comparisons in (votes, votes + settled)
        )

        assert beside.position == pytest.approx(alone.position, abs=0.02)

    def test_identifies_position_on_disconnected_graphs_only_when_not_confounded(
        self,
    ) -> None:
        identifiable = Matchups.build(
            [
                Comparison('a', 'b', 1.0, 'c0'),
                Comparison('b', 'a', 1.0, 'c1'),
                Comparison('c', 'd', 1.0, 'c2'),
                Comparison('d', 'c', 1.0, 'c3'),
            ]
            * 10
        )
        confounded = Matchups.build(
            [
                Comparison('a', 'b', 1.0, 'c0'),
                Comparison('c', 'd', 1.0, 'c1'),
            ]
            * 10
        )

        identified = fit(identifiable, identify_position=True)
        dropped = fit(confounded, identify_position=True)

        assert identified.position > 1.0
        assert dropped.position == pytest.approx(0.0)

    def test_keeps_a_system_that_wins_every_vote_finite(self) -> None:
        comparisons = [
            Comparison('large', 'small', 1.0, f'case-{i}') for i in range(20)
        ] + [Comparison('small', 'large', 0.0, f'case-{i}') for i in range(20)]

        result = fit(Matchups.build(comparisons))

        assert np.isfinite(result.strength).all()
        assert 6 < result.strength[0] - result.strength[1] < 8

    @pytest.mark.parametrize(
        'covariate',
        [
            pytest.param([0.0] * 9, id='zero'),
            pytest.param([1.0] * 9, id='position'),
            pytest.param([1e16] * 9, id='scale-dependent-rank-tolerance'),
            pytest.param([1.0, -1.0] * 4 + [1.0], id='system-contrast'),
            pytest.param([1.0, -1.0] * 4 + [7.0], id='zero-weight-variation'),
        ],
    )
    def test_omits_a_covariate_confounded_with_the_weighted_base_design(
        self, covariate: list[float]
    ) -> None:
        comparisons = [
            Comparison('large', 'small', 0.75, 'a'),
            Comparison('small', 'large', 0.25, 'a'),
        ] * 4 + [Comparison('large', 'small', 0.5, 'ignored', weight=0)]
        matchups = Matchups.build(comparisons)
        base = fit(matchups)

        result = fit(matchups, np.array(covariate))

        assert result.covariate is None
        assert result.strength == pytest.approx(base.strength)
        assert result.position == pytest.approx(base.position)

    def test_raises_when_the_loss_cannot_be_minimized(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        matchups = Matchups.build(
            [
                Comparison('large', 'small', 1.0, 'a'),
                Comparison('small', 'large', 1.0, 'a'),
            ]
        )
        failure = SimpleNamespace(success=False, message='iteration limit')

        def minimize(*args: object, **kwargs: object) -> SimpleNamespace:
            return failure

        monkeypatch.setattr(optimize, 'minimize', minimize)

        with pytest.raises(RuntimeError, match='did not converge: iteration limit'):
            fit(matchups)

    def test_fits_on_one_blas_thread(self, monkeypatch: pytest.MonkeyPatch) -> None:
        thread_limit = 8
        threads: list[int] = []
        minimize = optimize.minimize

        @contextmanager
        def limit_threads(*, limits: int, user_api: str) -> Generator[None]:
            nonlocal thread_limit
            assert user_api == 'blas'
            previous, thread_limit = thread_limit, limits
            try:
                yield
            finally:
                thread_limit = previous

        def recording(*args: Any, **kwargs: Any) -> Any:
            threads.append(thread_limit)
            return minimize(*args, **kwargs)

        monkeypatch.setattr(ranking, 'threadpool_limits', limit_threads)
        monkeypatch.setattr(optimize, 'minimize', recording)

        fit(Matchups.build(simulate(60)))

        assert threads == [1]
