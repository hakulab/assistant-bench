"""Archived Elo Bradley-Terry ratings, actor weights, and descriptive diagnostics."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from scipy import optimize, special, stats

from assistant_bench.scoring.ranking import (
    L2_PENALTY,
    Comparison,
    Fit,
    Floats,
    Matchups,
    PointRatings,
    design,
    fit,
)


SplitUnavailable = Literal[
    'insufficient_cases',
    'no_common_field',
    'disconnected_field',
    'unidentifiable_field',
    'separated_fit',
]

CAP = 100
ELO_PER_LOGIT = 400 / math.log(10)
ANCHOR = 1000.0
INTERVAL_LEVEL = 0.95
# The linear program's optimum above which a round counts as separated.
SEPARATION_TOLERANCE = 1e-7


# ── Actor Weights ──


def actor_weights(actors: Sequence[str]) -> tuple[float, ...]:
    """Weight aligned ordinary choices so each actor's total is at most `CAP`.

    Pass the complete eligible family evaluation before taking any subset.
    Repeats and inactive choices do not belong in `actors`.
    """
    counts = Counter(actors)
    return tuple(min(1.0, CAP / counts[actor]) for actor in actors)


# ── Ratings and Uncertainty ──


@dataclass(frozen=True)
class Uncertainty:
    """A component's case-clustered covariance and its t(G − 1) quantile.

    `covariance` holds the centered strengths in squared logits, and `critical` the
    two-sided `INTERVAL_LEVEL` quantile over the component's G cases.
    """

    covariance: Floats
    critical: float

    def half_widths(self) -> Floats:
        widths: Floats = (
            self.critical * ELO_PER_LOGIT * np.sqrt(np.diag(self.covariance))
        )
        return widths

    def separates(self, ratings: PointRatings, leader: str, other: str) -> bool:
        """Whether a two-sided Wald test of the two systems' gap rejects a tie."""
        i, j = (ratings.systems.index(system) for system in (leader, other))
        gap = (ratings.score[i] - ratings.score[j]) / ELO_PER_LOGIT
        c = self.covariance
        return bool(abs(gap) > self.critical * np.sqrt(c[i, i] + c[j, j] - 2 * c[i, j]))


@dataclass(frozen=True)
class Component:
    """The point fit of one connected component."""

    root: str
    """System incident on the component's greatest effective vote weight."""
    anchor: str
    """System at `ANCHOR`, the reference when the component holds it, else the root."""
    ratings: PointRatings
    cases: int
    """Cases with a weighted comparison, the clusters behind `uncertainty`."""
    uncertainty: Uncertainty | None
    """Null below two cases, where no clustered variance exists, or when the
    comparisons are separated, where the variance collapses toward zero."""


def rate_root(
    comparisons: Sequence[Comparison], order: Sequence[str], reference: str
) -> Component:
    """Fit the component of the root, given at least one comparison.

    The root is the system incident on the greatest effective vote weight, and
    `order` breaks ties. The reference anchors the component when it belongs to it,
    and the root anchors it otherwise.
    """
    matchups = Matchups.build(comparisons)
    root = matchups.root(order)
    component = matchups.component(root)
    anchor = reference if reference in component.systems else root
    point = fit(component)
    cases = _weighted_cases(component)
    return Component(
        root,
        anchor,
        _point_ratings(component.systems, point, anchor),
        cases,
        None
        if cases < 2 or _separated(component)
        else Uncertainty(
            _covariance(component, point),
            float(stats.t.ppf((1 + INTERVAL_LEVEL) / 2, cases - 1)),
        ),
    )


def rate_point(matchups: Matchups, anchor: str) -> PointRatings:
    """Place the anchor system's point score at `ANCHOR`."""
    return _point_ratings(matchups.systems, fit(matchups), anchor)


# ── Diagnostics ──


@dataclass(frozen=True)
class SplitDifference:
    systems: tuple[str, ...]
    difference: Floats
    half_width: Floats


@dataclass(frozen=True)
class SplitComparison:
    """Case counts on the common field, or available counts when none exists."""

    cases: tuple[int, int]
    difference: SplitDifference | None = None
    unavailable: SplitUnavailable | None = None


def split_difference(
    public: Sequence[Comparison], held_out: Sequence[Comparison]
) -> SplitComparison:
    splits = [[row for row in split if row.weight > 0] for split in (public, held_out)]
    counts = [len({row.case for row in split}) for split in splits]
    fields = [
        {system for row in split for system in (row.left, row.right)}
        for split in splits
    ]
    common = fields[0] & fields[1]
    if len(common) < 2:
        return SplitComparison((counts[0], counts[1]), unavailable='no_common_field')
    splits = [
        [row for row in split if {row.left, row.right} <= common] for split in splits
    ]
    counts = [len({row.case for row in split}) for split in splits]
    cases = counts[0], counts[1]
    if min(cases) < 30:
        return SplitComparison(cases, unavailable='insufficient_cases')
    matchups = [Matchups.build(split) for split in splits]
    if any(set(rows.systems) != common for rows in matchups):
        return SplitComparison(cases, unavailable='disconnected_field')
    if any(
        len(rows.component(rows.systems[0]).systems) != len(common) for rows in matchups
    ):
        return SplitComparison(cases, unavailable='disconnected_field')
    for rows in matchups:
        matrix = design(rows.left, rows.right, rows.sided, len(common), [])
        required_rank = len(common) - 1 + int(bool(np.any(rows.sided)))
        if np.linalg.matrix_rank(matrix) < required_rank:
            return SplitComparison(cases, unavailable='unidentifiable_field')
        if _separated(rows):
            return SplitComparison(cases, unavailable='separated_fit')
    points = [fit(rows) for rows in matchups]
    covariance = sum(
        (_covariance(rows, point) for rows, point in zip(matchups, points, strict=True))
    )
    critical = float(
        stats.t.ppf(
            (1 + INTERVAL_LEVEL) / 2,
            min(_weighted_cases(rows) for rows in matchups) - 1,
        )
    )
    return SplitComparison(
        cases,
        SplitDifference(
            matchups[0].systems,
            ELO_PER_LOGIT * (points[0].strength - points[1].strength),
            critical * ELO_PER_LOGIT * np.sqrt(np.diag(covariance)),
        ),
    )


def length_feature(
    lengths: Sequence[tuple[int, int]], weights: Sequence[float]
) -> Floats | None:
    """Return the weighted z-score of each vote's (A − B) / (A + B) output lengths.

    Returns None when every vote has the same relative length difference.
    """
    a = np.array([left for left, _ in lengths])
    b = np.array([right for _, right in lengths])
    total = a + b
    relative = np.divide(a - b, total, out=np.zeros(len(lengths)), where=total > 0)
    if not lengths or np.ptp(relative) == 0:
        return None

    centered = relative - np.average(relative, weights=weights)
    feature: Floats = centered / np.sqrt(np.average(centered**2, weights=weights))
    return feature


def split_half_tau(votes: Sequence[Comparison], root: str) -> float | None:
    """Compare the point orders fit to alternating votes, if each half has the root.

    The orders cover the systems both halves connect to the root. Alternating
    votes form the halves, since a round may have only two or three voters.
    """
    halves = [votes[half::2] for half in (0, 1)]
    if not all(any(root in (c.left, c.right) for c in half) for half in halves):
        return None

    first, second = (
        dict(zip(fitted.systems, fit(fitted).strength, strict=True))
        for fitted in (Matchups.build(half).component(root) for half in halves)
    )
    shared = sorted(first.keys() & second.keys())
    return rank_agreement(
        np.array([first[s] for s in shared]), np.array([second[s] for s in shared])
    )


def rank_agreement(first: Floats, second: Floats) -> float | None:
    """Return Kendall's τ between two score vectors, undefined below two systems."""
    if len(first) < 2:
        return None

    statistic = float(stats.kendalltau(first, second).statistic)
    return None if np.isnan(statistic) else statistic


# ── Helpers ──


def _point_ratings(systems: tuple[str, ...], point: Fit, anchor: str) -> PointRatings:
    shift = point.strength[systems.index(anchor)]
    return PointRatings(
        systems=systems, score=ANCHOR + ELO_PER_LOGIT * (point.strength - shift)
    )


def _weighted_cases(matchups: Matchups) -> int:
    return len(np.unique(matchups.case[matchups.weight > 0]))


def _separated(matchups: Matchups) -> bool:
    """Whether some strengths and left-side advantage order every decided row.

    Such a direction fits every win and loss at least as well as a tie, with the
    half scores tied, and strictly fits some. Without the penalty the fit would
    then diverge, so the sandwich collapses toward zero.
    """
    weighted = matchups.weight > 0
    x = design(
        matchups.left, matchups.right, matchups.sided, len(matchups.systems), []
    )[weighted]
    score = matchups.score[weighted]
    sign = np.sign(score - 0.5)
    decided = x[sign != 0] * sign[sign != 0, None]
    tied = x[sign == 0]
    result = optimize.linprog(
        -decided.sum(axis=0),
        A_ub=-decided,
        b_ub=np.zeros(len(decided)),
        A_eq=tied if len(tied) else None,
        b_eq=np.zeros(len(tied)) if len(tied) else None,
        bounds=(-1, 1),
    )
    if result.fun is None:
        raise RuntimeError(f'the separation check did not solve: {result.message}')
    return bool(-result.fun > SEPARATION_TOLERANCE)


def _covariance(matchups: Matchups, point: Fit) -> Floats:
    """Return the CR1 sandwich covariance of the strengths, by case.

    The score sums of each case form the meat, scaled by G / (G − 1) over the G
    cases with a weighted comparison, so votes on one case count as one draw.
    Each design row sums to zero over the strengths, and the penalty is equal
    across them, so the covariance already lies on the centered strengths.
    """
    k = len(matchups.systems)
    x = design(matchups.left, matchups.right, matchups.sided, k, [])
    p = special.expit(x @ np.append(point.strength, point.position))
    penalty = np.zeros(k + 1)
    penalty[:k] = L2_PENALTY

    hessian = x.T @ (x * (matchups.weight * p * (1 - p))[:, None]) + np.diag(penalty)
    _, cluster = np.unique(matchups.case, return_inverse=True)
    sums = np.zeros((cluster.max() + 1, k + 1))
    np.add.at(sums, cluster, x * (matchups.weight * (p - matchups.score))[:, None])
    clusters = _weighted_cases(matchups)

    # The left-side column is empty when no comparison is sided, which leaves the
    # Hessian singular in that direction alone.
    bread = np.linalg.pinv(hessian)
    meat = sums @ bread[:, :k] * math.sqrt(clusters / (clusters - 1))
    covariance: Floats = meat.T @ meat
    return covariance
