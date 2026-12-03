import pytest

from trips.domain import RiskLevel as L
from trips.domain import WeatherSample
from trips.services.risk import apply_load_rules, assess, rain_level, snow_level, wind_level


@pytest.mark.parametrize(
    ("mph", "level"),
    [
        (0, L.LOW), (24.9, L.LOW),
        (25, L.MODERATE), (34.9, L.MODERATE),
        (35, L.HIGH), (44.9, L.HIGH),
        (45, L.SEVERE), (54.9, L.SEVERE),
        (55, L.NO_TRAVEL), (80, L.NO_TRAVEL),
    ],
)  # fmt: skip
def test_wind_thresholds(mph, level):
    assert wind_level(mph) == level


@pytest.mark.parametrize(
    ("inches", "level"),
    [
        (0, L.LOW), (0.099, L.LOW),
        (0.10, L.MODERATE), (0.249, L.MODERATE),
        (0.25, L.HIGH), (0.499, L.HIGH),
        (0.50, L.SEVERE), (1.00, L.SEVERE),  # spec: No Travel is "> 1.00"
        (1.001, L.NO_TRAVEL),
    ],
)  # fmt: skip
def test_rain_thresholds(inches, level):
    assert rain_level(inches) == level


@pytest.mark.parametrize(
    ("inches", "level"),
    [
        (0, L.LOW), (0.49, L.LOW),
        (0.5, L.MODERATE), (0.99, L.MODERATE),
        (1.0, L.HIGH), (1.99, L.HIGH),
        (2.0, L.SEVERE), (3.0, L.SEVERE),  # spec: No Travel is "> 3.0"
        (3.01, L.NO_TRAVEL),
    ],
)  # fmt: skip
def test_snow_thresholds(inches, level):
    assert snow_level(inches) == level


@pytest.mark.parametrize(
    ("mph", "load", "level"),
    [
        # 45–54 mph: No Travel only when load > 30,000
        (45, 30_000, L.SEVERE), (45, 30_001, L.NO_TRAVEL), (54.9, 40_000, L.NO_TRAVEL),
        # 35–44 mph: Severe only when load > 40,000
        (35, 40_000, L.HIGH), (35, 40_001, L.SEVERE), (44.9, 80_000, L.SEVERE),
        # outside the bands the load does not matter
        (34.9, 80_000, L.MODERATE), (55, 1, L.NO_TRAVEL), (10, 80_000, L.LOW),
    ],
)  # fmt: skip
def test_load_rules(mph, load, level):
    escalated, _ = apply_load_rules(mph, load, wind_level(mph))
    assert escalated == level


def test_load_rule_reason_is_reported():
    result = assess(WeatherSample(47, 60, 0, 0), load_lb=35_000)
    assert result.level == L.NO_TRAVEL
    assert any("30,000" in r for r in result.reasons)


def test_checkpoint_level_is_worst_of_wind_rain_snow():
    result = assess(WeatherSample(wind_mph=26, gust_mph=30, rain_in_hr=0.3, snow_in_hr=0.6), 10_000)
    assert (result.wind_level, result.rain_level, result.snow_level) == (
        L.MODERATE,
        L.HIGH,
        L.MODERATE,
    )
    assert result.level == L.HIGH


def test_load_escalation_beats_lighter_precipitation():
    result = assess(WeatherSample(wind_mph=40, gust_mph=55, rain_in_hr=0.3, snow_in_hr=0), 45_000)
    assert result.wind_level == L.SEVERE
    assert result.level == L.SEVERE


def test_gusts_are_not_scored():
    result = assess(WeatherSample(wind_mph=10, gust_mph=70, rain_in_hr=0, snow_in_hr=0), 45_000)
    assert result.level == L.LOW
