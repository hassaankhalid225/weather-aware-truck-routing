"""Weather risk rules from the assignment, as small pure functions.

Boundary convention (documented in the README):
* Each band includes its lower bound and excludes its upper bound, so a value that
  sits exactly on a shared edge (e.g. rain 0.25 in/hr) falls into the *worse* band.
* The top band is written with a strict ">" in the spec for rain and snow
  ("> 1.00", "> 3.0"), so exactly 1.00 in/hr rain or 3.0 in/hr snow is Severe,
  not No Travel. Wind uses ">= 55" for No Travel, as written.
"""

from __future__ import annotations

from trips.domain import RiskAssessment, RiskLevel, WeatherSample

# Lower bounds of Moderate, High, Severe and No Travel.
WIND_MPH = (25.0, 35.0, 45.0, 55.0)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)

LOAD_NO_TRAVEL_LB = 30_000  # 45–54 mph wind with load above this -> No Travel
LOAD_SEVERE_LB = 40_000  # 35–44 mph wind with load above this -> Severe


def _band(value: float, bounds: tuple[float, float, float, float], strict_top: bool) -> RiskLevel:
    moderate, high, severe, no_travel = bounds
    if value > no_travel or (not strict_top and value == no_travel):
        return RiskLevel.NO_TRAVEL
    if value >= severe:
        return RiskLevel.SEVERE
    if value >= high:
        return RiskLevel.HIGH
    if value >= moderate:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def wind_level(wind_mph: float) -> RiskLevel:
    return _band(wind_mph, WIND_MPH, strict_top=False)


def rain_level(rain_in_hr: float) -> RiskLevel:
    return _band(rain_in_hr, RAIN_IN_HR, strict_top=True)


def snow_level(snow_in_hr: float) -> RiskLevel:
    return _band(snow_in_hr, SNOW_IN_HR, strict_top=True)


def apply_load_rules(
    wind_mph: float, load_lb: float, level: RiskLevel
) -> tuple[RiskLevel, str | None]:
    """Escalate the wind level for heavy loads. Returns (new level, rule text or None).

    * >= 55 mph: No Travel for any load (already the wind level itself).
    * 45–54 mph and load > 30,000 lb: No Travel.
    * 35–44 mph and load > 40,000 lb: Severe.
    """
    if WIND_MPH[2] <= wind_mph < WIND_MPH[3] and load_lb > LOAD_NO_TRAVEL_LB:
        return max(level, RiskLevel.NO_TRAVEL), (
            f"Load {load_lb:,.0f} lb > {LOAD_NO_TRAVEL_LB:,} lb in 45–54 mph wind → No Travel"
        )
    if WIND_MPH[1] <= wind_mph < WIND_MPH[2] and load_lb > LOAD_SEVERE_LB:
        return max(level, RiskLevel.SEVERE), (
            f"Load {load_lb:,.0f} lb > {LOAD_SEVERE_LB:,} lb in 35–44 mph wind → Severe"
        )
    return level, None


def assess(sample: WeatherSample, load_lb: float) -> RiskAssessment:
    """Checkpoint level = worst of wind (after load rules), rain and snow.

    Classification uses sustained wind; gusts are reported but not scored.
    """
    raw_wind = wind_level(sample.wind_mph)
    wind, load_rule = apply_load_rules(sample.wind_mph, load_lb, raw_wind)
    rain = rain_level(sample.rain_in_hr)
    snow = snow_level(sample.snow_in_hr)
    level = max(wind, rain, snow)

    reasons: list[str] = []
    if raw_wind > RiskLevel.LOW:
        reasons.append(f"Wind {sample.wind_mph:.0f} mph → {raw_wind.label}")
    if load_rule:
        reasons.append(load_rule)
    if rain > RiskLevel.LOW:
        reasons.append(f"Rain {sample.rain_in_hr:.2f} in/hr → {rain.label}")
    if snow > RiskLevel.LOW:
        reasons.append(f"Snow {sample.snow_in_hr:.2f} in/hr → {snow.label}")
    if not reasons:
        reasons.append("All conditions below Moderate thresholds")
    return RiskAssessment(level, wind, rain, snow, tuple(reasons))


def thresholds_payload() -> dict[str, object]:
    """Thresholds exposed to the UI so the legend and heatmap never drift from the rules."""
    return {
        "wind_mph": list(WIND_MPH),
        "rain_in_hr": list(RAIN_IN_HR),
        "snow_in_hr": list(SNOW_IN_HR),
        "load_no_travel_lb": LOAD_NO_TRAVEL_LB,
        "load_severe_lb": LOAD_SEVERE_LB,
        "levels": [level.key for level in RiskLevel],
    }
