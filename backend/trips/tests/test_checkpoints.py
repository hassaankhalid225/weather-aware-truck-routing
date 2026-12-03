from datetime import timedelta

import pytest

from trips.services.checkpoints import build_checkpoints, checkpoint_miles, locate
from trips.tests.factories import DEPART, straight_route


@pytest.mark.parametrize(
    ("total", "interval", "expected"),
    [
        (100, 25, [0, 25, 50, 75, 100]),
        (60, 25, [0, 25, 50, 60]),
        (20, 25, [0, 20]),
        (50.03, 25, [0, 25, 50.03]),  # 50 is within 0.05 mi of the end: merged
        (30, 10, [0, 10, 20, 30]),
    ],
)
def test_checkpoint_spacing(total, interval, expected):
    assert checkpoint_miles(total, interval) == pytest.approx(expected)


def test_checkpoint_spacing_rejects_bad_interval():
    with pytest.raises(ValueError):
        checkpoint_miles(100, 0)


def test_checkpoints_follow_the_route_with_etas():
    route = straight_route(miles=100, mph=50)
    cps = build_checkpoints(route, 25, DEPART)
    total = route.distance_miles
    assert [cp.index for cp in cps] == list(range(len(cps)))
    assert cps[0].mile == 0 and cps[-1].mile == pytest.approx(total)
    assert cps[0].point == route.points[0]
    assert cps[-1].point.lon == pytest.approx(route.points[-1].lon)
    for cp in cps:
        # constant 50 mph: ETA = departure + mile / 50 hours
        assert cp.eta == pytest.approx(
            DEPART + timedelta(hours=cp.mile / 50), abs=timedelta(seconds=1)
        )


def test_locate_interpolates_between_points():
    route = straight_route(miles=100, mph=60, n=3)
    point, seconds = locate(route, route.distance_miles / 4)
    assert seconds == pytest.approx(route.duration_seconds / 4, rel=1e-3)
    assert route.points[0].lon < point.lon < route.points[1].lon


def test_locate_clamps_outside_route():
    route = straight_route()
    assert locate(route, -5)[1] == 0
    assert locate(route, 1e9)[1] == pytest.approx(route.duration_seconds)
