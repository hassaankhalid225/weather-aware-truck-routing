import pytest

from trips.domain import RiskLevel as L
from trips.services.recommendation import RouteScore, explain, rank, score_route, segment_levels
from trips.tests.factories import assessed


def score(rid, nt=0.0, sev=0.0, high=0.0, avg=0.0, hours=10.0):
    miles = dict.fromkeys(L, 0.0)
    miles.update({L.NO_TRAVEL: nt, L.SEVERE: sev, L.HIGH: high})
    return RouteScore(rid, miles, avg, hours * 3600, 500)


def test_segment_takes_worse_endpoint():
    cps = assessed([L.LOW, L.HIGH, L.LOW, L.LOW])
    assert segment_levels(cps) == [(10, L.HIGH), (10, L.HIGH), (10, L.LOW)]


def test_miles_by_level_and_distance_weighted_average():
    cps = assessed([L.LOW, L.SEVERE, L.LOW])  # two 10-mile stretches, both Severe
    cps[2].mile = 40  # second stretch is 30 miles
    s = score_route("A", cps, 3600, 40)
    assert s.miles_by_level[L.SEVERE] == pytest.approx(40)
    assert s.miles_by_level[L.LOW] == 0
    assert s.average_risk == pytest.approx(3.0)


def test_average_risk_weights_by_distance():
    cps = assessed([L.LOW, L.LOW, L.MODERATE])
    cps[1].mile, cps[2].mile = 30, 40  # 30 mi Low, then 10 mi Moderate (worse endpoint)
    s = score_route("A", cps, 3600, 40)
    assert s.average_risk == pytest.approx((30 * 0 + 10 * 1) / 40)
    assert s.miles_by_level[L.MODERATE] == pytest.approx(10)


def test_unassessed_checkpoints_are_rejected():
    cps = assessed([L.LOW, L.LOW])
    cps[1].risk = None
    with pytest.raises(ValueError):
        segment_levels(cps)


@pytest.mark.parametrize(
    ("scores", "winner"),
    [
        # 1) fewest Severe miles wins even if slower and riskier on average
        ([score("A", sev=10, hours=5), score("B", sev=0, high=200, avg=2, hours=9)], "B"),
        # 2) Severe tied -> fewest High miles
        ([score("A", sev=5, high=30), score("B", sev=5, high=10, avg=3)], "B"),
        # 3) Severe and High tied -> lowest average risk
        ([score("A", high=10, avg=0.8, hours=5), score("B", high=10, avg=0.5, hours=8)], "B"),
        # 4) all risk tied -> shortest travel time
        ([score("A", avg=0.2, hours=8), score("B", avg=0.2, hours=7)], "B"),
        # No Travel ranks before Severe: any No Travel miles lose to many Severe miles
        ([score("A", nt=1, hours=1), score("B", sev=300, hours=20)], "B"),
    ],
)
def test_ranking_order(scores, winner):
    assert rank(scores)[0].route_id == winner


def test_floating_noise_does_not_decide_ties():
    a = score("A", sev=10.000001, hours=9)
    b = score("B", sev=10.0, hours=8)
    assert rank([a, b])[0].route_id == "B"  # severe miles tie at 0.1 mi -> time decides


def test_full_tie_keeps_input_order():
    assert [s.route_id for s in rank([score("A"), score("B"), score("C")])] == ["A", "B", "C"]


@pytest.mark.parametrize(
    ("scores", "fragment"),
    [
        ([score("A", nt=5), score("B", nt=10)], "fewest No Travel miles"),
        ([score("A", sev=5), score("B", sev=10)], "fewest Severe miles"),
        ([score("A", high=5), score("B", high=10)], "fewest High miles"),
        ([score("A", avg=0.1), score("B", avg=0.3)], "lowest average risk"),
        ([score("A", hours=7), score("B", hours=8)], "fastest (1 h 00 min quicker"),
        ([score("A"), score("B")], "tied on every criterion"),
        # A and B tie; the reason explains the win over C and mentions the tie
        ([score("A"), score("B"), score("C", sev=4)], "Route B ties with it"),
        ([score("A"), score("B"), score("C", sev=4)], "4.0 mi on Route C"),
        ([score("A")], "only drivable option"),
    ],
)
def test_reason_names_deciding_criterion(scores, fragment):
    assert fragment in explain(rank(scores))
