"""Turn checkpoint risk into per-route numbers, then pick the best route.

Ranking (lower is better, compared in this order):
  0. miles at No Travel   (our addition: No Travel is worse than Severe, so it ranks first)
  1. miles at Severe
  2. miles at High
  3. distance-weighted average risk (Low=0 ... No Travel=4)
  4. travel time
Miles are compared after rounding to 0.1 mi and average risk to 0.01, so floating-point
noise never decides a tie. If everything ties, the earlier route (by id) wins.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from trips.domain import Checkpoint, RiskLevel


@dataclass(frozen=True)
class RouteScore:
    route_id: str
    miles_by_level: dict[RiskLevel, float]
    average_risk: float
    duration_seconds: float
    distance_miles: float

    def sort_key(self) -> tuple[float, ...]:
        m = self.miles_by_level
        return (
            round(m[RiskLevel.NO_TRAVEL], 1),
            round(m[RiskLevel.SEVERE], 1),
            round(m[RiskLevel.HIGH], 1),
            round(self.average_risk, 2),
            round(self.duration_seconds),
        )


def segment_levels(checkpoints: list[Checkpoint]) -> list[tuple[float, RiskLevel]]:
    """(length, level) for each stretch between consecutive checkpoints.

    A stretch takes the worse level of its two end checkpoints.
    """
    out = []
    for a, b in pairwise(checkpoints):
        if a.risk is None or b.risk is None:
            raise ValueError("checkpoints must be assessed before scoring")
        out.append((b.mile - a.mile, max(a.risk.level, b.risk.level)))
    return out


def score_route(
    route_id: str, checkpoints: list[Checkpoint], duration_seconds: float, distance_miles: float
) -> RouteScore:
    miles = dict.fromkeys(RiskLevel, 0.0)
    weighted = 0.0
    total = 0.0
    for length, level in segment_levels(checkpoints):
        miles[level] += length
        weighted += length * int(level)
        total += length
    average = weighted / total if total > 0 else 0.0
    return RouteScore(route_id, miles, average, duration_seconds, distance_miles)


def rank(scores: list[RouteScore]) -> list[RouteScore]:
    """Best first. ``sorted`` is stable, so full ties keep the input order."""
    return sorted(scores, key=RouteScore.sort_key)


_CRITERIA = ("No Travel", "Severe", "High")  # labels for sort_key positions 0..2


def _fmt_duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, mins = divmod(minutes, 60)
    return f"{hours} h {mins:02d} min" if hours else f"{mins} min"


def _versus(best: RouteScore, other: RouteScore) -> str:
    """Why ``best`` ranks above ``other``: the first criterion where they differ."""
    bk, ok = best.sort_key(), other.sort_key()
    for i, label in enumerate(_CRITERIA):
        if bk[i] < ok[i]:
            return (
                f"Route {best.route_id} has the fewest {label} miles "
                f"({bk[i]:.1f} mi vs {ok[i]:.1f} mi on Route {other.route_id})."
            )
    if bk[3] < ok[3]:
        return (
            f"Routes tie on No Travel, Severe and High miles; Route {best.route_id} has the "
            f"lowest average risk ({bk[3]:.2f} vs {ok[3]:.2f} on Route {other.route_id})."
        )
    saved = _fmt_duration(other.duration_seconds - best.duration_seconds)
    return (
        f"Routes tie on weather risk; Route {best.route_id} is the fastest "
        f"({saved} quicker than Route {other.route_id})."
    )


def explain(ranked: list[RouteScore]) -> str:
    """Plain-English reason the first route won, naming the criterion that decided it.

    The winner is compared with the best route that ranks *differently*; routes that tie
    with it on every criterion are mentioned separately.
    """
    best = ranked[0]
    if len(ranked) == 1:
        return f"Route {best.route_id} is the only drivable option found."
    ties = [s.route_id for s in ranked[1:] if s.sort_key() == best.sort_key()]
    rest = [s for s in ranked[1:] if s.sort_key() != best.sort_key()]
    if not rest:
        return f"Routes are tied on every criterion; Route {best.route_id} is listed first."
    reason = _versus(best, rest[0])
    if ties:
        names = " and ".join(f"Route {t}" for t in ties)
        reason += (
            f" {names} ties with it on every criterion; Route {best.route_id} is listed first."
        )
    return reason


def has_no_travel(score: RouteScore) -> bool:
    return score.miles_by_level[RiskLevel.NO_TRAVEL] > 0
