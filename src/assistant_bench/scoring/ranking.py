"""Shared penalized Bradley-Terry core for pairwise vote models."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import numpy.typing as npt
from scipy import optimize, sparse, special
from threadpoolctl import threadpool_limits

from assistant_bench.families import Choice


type Floats = npt.NDArray[np.float64]
type Indices = npt.NDArray[np.intp]

# Keeps the strength of a system that wins every vote finite.
L2_PENALTY = 0.01
LEFT_SCORE: dict[Choice, float] = {'a': 1.0, 'b': 0.0, 'tie': 0.5, 'both_bad': 0.5}


# ── Models ──


class Comparison(NamedTuple):
    """One vote or a share of one, with `score` the left side's result.

    `score` is 1, 0, or 0.5 for a tie, and `weight` the share of a vote it counts.
    `sided` marks a vote, whose pane order the left-side intercept models.
    """

    left: str
    right: str
    score: float
    case: str
    weight: float = 1.0
    sided: bool = True
    both_bad: bool = False


@dataclass(frozen=True)
class Matchups:
    """Comparisons as parallel arrays of system and case indices.

    `sided` holds 1 for a row that the left-side intercept applies to, else 0.
    """

    systems: tuple[str, ...]
    left: Indices
    right: Indices
    case: Indices
    score: Floats
    weight: Floats
    sided: Floats

    @classmethod
    def build(cls, comparisons: Sequence[Comparison]) -> Matchups:
        systems = tuple(
            sorted({c.left for c in comparisons} | {c.right for c in comparisons})
        )
        index = {system: i for i, system in enumerate(systems)}
        cases = {
            case: i for i, case in enumerate(sorted({c.case for c in comparisons}))
        }

        return cls(
            systems=systems,
            left=np.array([index[c.left] for c in comparisons], dtype=np.intp),
            right=np.array([index[c.right] for c in comparisons], dtype=np.intp),
            case=np.array([cases[c.case] for c in comparisons], dtype=np.intp),
            score=np.array([c.score for c in comparisons], dtype=np.float64),
            weight=np.array([c.weight for c in comparisons], dtype=np.float64),
            sided=np.array([c.sided for c in comparisons], dtype=np.float64),
        )

    def component(self, system: str) -> Matchups:
        """Keep the systems that comparisons connect to `system`, with their rows.

        Strengths are comparable only within one connected component, since the
        penalty centers each component on its own.
        """
        kept = _connected(
            self.left, self.right, len(self.systems), self.systems.index(system)
        )
        rows = kept[self.left]
        index = np.cumsum(kept) - 1

        return Matchups(
            systems=tuple(
                s for s, keep in zip(self.systems, kept, strict=True) if keep
            ),
            left=index[self.left[rows]],
            right=index[self.right[rows]],
            case=self.case[rows],
            score=self.score[rows],
            weight=self.weight[rows],
            sided=self.sided[rows],
        )

    def root(self, order: Sequence[str]) -> str:
        """Return the system incident on the greatest effective vote weight.

        Only sided rows count as votes. A tie follows `order`, then the name.
        """
        sided = self.sided > 0
        rows = np.concatenate([self.left[sided], self.right[sided]])
        weights = np.concatenate([self.weight[sided], self.weight[sided]])
        counts = np.bincount(rows, weights=weights, minlength=len(self.systems))
        votes = dict(zip(self.systems, counts, strict=True))
        position = {system: i for i, system in enumerate(order)}

        return min(
            self.systems,
            key=lambda system: (
                -votes[system],
                position.get(system, len(position)),
                system,
            ),
        )


@dataclass(frozen=True)
class Fit:
    """Strengths in logits with mean zero, plus the left side's advantage."""

    strength: Floats
    position: float
    covariate: float | None


@dataclass(frozen=True)
class PointRatings:
    systems: tuple[str, ...]
    score: Floats


# ── Fitting ──


def fit(
    matchups: Matchups,
    covariate: Floats | None = None,
    *,
    identify_position: bool = False,
) -> Fit:
    """Fit Bradley-Terry with a left-side intercept by penalized logistic loss.

    `covariate` adds a per-vote feature, which the fit drops unless it is
    identifiable apart from the system and position effects.
    """
    columns: list[Floats] = [] if covariate is None else [covariate]
    x = design(
        matchups.left, matchups.right, matchups.sided, len(matchups.systems), columns
    )

    # With a thread per core, scipy's OpenBLAS burns several cores during each tiny
    # L-BFGS-B fit, which on a loaded host slows the fit itself.
    with threadpool_limits(limits=1, user_api='blas'):
        if identify_position:
            observed = x[matchups.weight > 0, : len(matchups.systems) + 1]
            if np.linalg.matrix_rank(observed) <= np.linalg.matrix_rank(
                observed[:, :-1]
            ):
                x[:, len(matchups.systems)] = 0
        if covariate is not None:
            observed = x[matchups.weight > 0]
            if np.linalg.matrix_rank(observed) <= np.linalg.matrix_rank(
                observed[:, :-1]
            ):
                x = x[:, :-1]
        theta = fit_logistic(x, matchups.score, matchups.weight, len(matchups.systems))

    return _fit(theta, len(matchups.systems))


def fit_logistic(x: Floats, score: Floats, weights: Floats, k: int) -> Floats:
    """Fit a logistic predictor with L2 shrinkage on its first `k` columns."""
    penalty = np.zeros(x.shape[1])
    penalty[:k] = L2_PENALTY

    def loss(theta: Floats) -> tuple[float, Floats]:
        z = x @ theta
        nll = weights @ (score * np.logaddexp(0, -z) + (1 - score) * np.logaddexp(0, z))
        gradient = x.T @ (weights * (special.expit(z) - score))
        return float(nll + penalty @ theta**2 / 2), gradient + penalty * theta

    result = optimize.minimize(
        loss,
        np.zeros(x.shape[1]),
        jac=True,
        method='L-BFGS-B',
    )
    if not result.success:
        raise RuntimeError(f'the Bradley-Terry fit did not converge: {result.message}')

    theta: Floats = result.x
    return theta


def design(
    left: Indices, right: Indices, sided: Floats, k: int, columns: list[Floats]
) -> Floats:
    """Build the Bradley-Terry design matrix with a sided column and extra columns."""
    rows = np.arange(len(left))
    x = np.zeros((len(left), k + 1 + len(columns)))
    x[rows, left] = 1
    x[rows, right] = -1
    x[:, k] = sided
    for offset, column in enumerate(columns, start=k + 1):
        x[:, offset] = column

    return x


# ── Helpers ──


def _connected(
    left: Indices, right: Indices, k: int, system: int
) -> npt.NDArray[np.bool_]:
    graph = sparse.coo_array((np.ones(len(left)), (left, right)), shape=(k, k))
    _, labels = sparse.csgraph.connected_components(graph, directed=False)
    connected: npt.NDArray[np.bool_] = labels == labels[system]
    return connected


def _fit(theta: Floats, k: int) -> Fit:
    strength = theta[:k] - theta[:k].mean()
    covariate = float(theta[k + 1]) if len(theta) > k + 1 else None
    return Fit(strength=strength, position=float(theta[k]), covariate=covariate)
