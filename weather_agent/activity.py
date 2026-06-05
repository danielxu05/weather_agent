from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional


@dataclass(frozen=True)
class ActivityProfile:
    key: str
    name: str
    min_temp_c: float
    ideal_temp_c: float
    max_temp_c: float
    max_precip_mm: float
    max_wind_kmh: float
    max_gust_kmh: float
    weights: Dict[str, float]


ACTIVITY_PROFILES: Dict[str, ActivityProfile] = {
    "golf": ActivityProfile(
        key="golf",
        name="Golf",
        min_temp_c=8.0,
        ideal_temp_c=19.0,
        max_temp_c=29.0,
        max_precip_mm=0.4,
        max_wind_kmh=24.0,
        max_gust_kmh=36.0,
        weights={
            "wind": 0.30,
            "rain": 0.30,
            "temperature": 0.18,
            "gusts": 0.12,
            "ground_wetness": 0.10,
        },
    ),
    "hiking": ActivityProfile(
        key="hiking",
        name="Hiking",
        min_temp_c=5.0,
        ideal_temp_c=16.0,
        max_temp_c=27.0,
        max_precip_mm=0.8,
        max_wind_kmh=30.0,
        max_gust_kmh=48.0,
        weights={
            "summit_wind": 0.25,
            "visibility": 0.22,
            "rain": 0.23,
            "freezing_level": 0.12,
            "temperature": 0.18,
        },
    ),
    "tennis": ActivityProfile(
        key="tennis",
        name="Tennis",
        min_temp_c=7.0,
        ideal_temp_c=20.0,
        max_temp_c=32.0,
        max_precip_mm=0.2,
        max_wind_kmh=22.0,
        max_gust_kmh=34.0,
        weights={
            "rain": 0.32,
            "wind": 0.24,
            "temperature": 0.18,
            "gusts": 0.14,
            "court_wetness": 0.12,
        },
    ),
}

ACTIVITY_ALIASES = {
    "golfing": "golf",
    "golf": "golf",
    "高尔夫": "golf",
    "打高尔夫": "golf",
    "hike": "hiking",
    "hiking": "hiking",
    "trail": "hiking",
    "徒步": "hiking",
    "爬山": "hiking",
    "登山": "hiking",
    "court": "tennis",
    "tennis": "tennis",
    "tennis court": "tennis",
    "tennis courts": "tennis",
    "网球": "tennis",
    "打网球": "tennis",
}


def normalize_activity(value: str) -> str:
    key = (value or "").strip().lower()
    key = ACTIVITY_ALIASES.get(key, key)
    if key not in ACTIVITY_PROFILES:
        raise ValueError("Unknown activity '{}'. Choose from: {}.".format(value, ", ".join(sorted(ACTIVITY_PROFILES))))
    return key


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def _score_temperature(temp_c: float, profile: ActivityProfile) -> float:
    if temp_c < profile.min_temp_c:
        return _clamp(1.0 - (profile.min_temp_c - temp_c) / 10.0)
    if temp_c > profile.max_temp_c:
        return _clamp(1.0 - (temp_c - profile.max_temp_c) / 10.0)

    half_range = max(1.0, (profile.max_temp_c - profile.min_temp_c) / 2.0)
    return _clamp(1.0 - abs(temp_c - profile.ideal_temp_c) / half_range)


def _score_threshold(value: float, good_value: float, bad_value: float) -> float:
    if value <= good_value:
        return 1.0
    if value >= bad_value:
        return 0.0
    return _clamp(1.0 - (value - good_value) / (bad_value - good_value))


def _score_visibility(visibility_m: Optional[float]) -> float:
    if visibility_m is None:
        return 0.75
    if visibility_m >= 16000:
        return 1.0
    if visibility_m <= 3000:
        return 0.0
    return _clamp((visibility_m - 3000.0) / 13000.0)


def _score_freezing_level(point: dict) -> float:
    freezing_level_m = point.get("freezing_level_m")
    elevation_m = point.get("elevation_m")
    if freezing_level_m is None or elevation_m is None:
        return 0.75
    clearance = float(freezing_level_m) - float(elevation_m)
    if clearance >= 600:
        return 1.0
    if clearance <= 0:
        return 0.0
    return _clamp(clearance / 600.0)


def _score_ground_wetness(window: Iterable[dict]) -> float:
    recent_precip = sum(float(point.get("precipitation_mm", 0.0) or 0.0) for point in window)
    return _score_threshold(recent_precip, good_value=0.5, bad_value=4.0)


def rate_conditions(profile: ActivityProfile, point: dict, nearby_points: Optional[List[dict]] = None) -> dict:
    wind_kmh = float(point.get("wind_speed_kmh", 0.0) or 0.0)
    gust_kmh = float(point.get("wind_gust_kmh", wind_kmh) or wind_kmh)
    precip_mm = float(point.get("precipitation_mm", 0.0) or 0.0)
    temp_c = float(point.get("temperature_c", 0.0) or 0.0)
    cloud_cover = float(point.get("cloud_cover_pct", 0.0) or 0.0)

    if profile.key == "golf":
        component_scores = {
            "wind": _score_threshold(wind_kmh, good_value=12.0, bad_value=profile.max_wind_kmh),
            "rain": _score_threshold(precip_mm, good_value=0.1, bad_value=profile.max_precip_mm),
            "temperature": _score_temperature(temp_c, profile),
            "gusts": _score_threshold(gust_kmh, good_value=22.0, bad_value=profile.max_gust_kmh),
            "ground_wetness": _score_ground_wetness(nearby_points or [point]),
        }
    elif profile.key == "tennis":
        component_scores = {
            "rain": _score_threshold(precip_mm, good_value=0.05, bad_value=profile.max_precip_mm),
            "wind": _score_threshold(wind_kmh, good_value=10.0, bad_value=profile.max_wind_kmh),
            "temperature": _score_temperature(temp_c, profile),
            "gusts": _score_threshold(gust_kmh, good_value=18.0, bad_value=profile.max_gust_kmh),
            "court_wetness": _score_threshold(
                sum(float(context_point.get("precipitation_mm", 0.0) or 0.0) for context_point in nearby_points or [point]),
                good_value=0.2,
                bad_value=2.0,
            ),
        }
    else:
        summit_wind = gust_kmh if point.get("terrain") == "mountain" else max(wind_kmh, gust_kmh * 0.8)
        component_scores = {
            "summit_wind": _score_threshold(summit_wind, good_value=18.0, bad_value=profile.max_gust_kmh),
            "visibility": _score_visibility(point.get("visibility_m")),
            "rain": _score_threshold(precip_mm, good_value=0.2, bad_value=profile.max_precip_mm),
            "freezing_level": _score_freezing_level(point),
            "temperature": _score_temperature(temp_c, profile),
        }

    weighted = sum(component_scores[name] * profile.weights[name] for name in profile.weights)
    return {
        "score": int(round(_clamp(weighted) * 100)),
        "component_scores": {key: round(value, 2) for key, value in component_scores.items()},
    }


def decision_label(score: int) -> str:
    if score >= 75:
        return "GO"
    if score >= 45:
        return "NOT IDEAL"
    return "AVOID"


def _risk_text(profile: ActivityProfile, point: dict, all_points: List[dict]) -> List[str]:
    risks: List[str] = []
    precip = float(point.get("precipitation_mm", 0.0) or 0.0)
    wind = float(point.get("wind_speed_kmh", 0.0) or 0.0)
    gust = float(point.get("wind_gust_kmh", wind) or wind)
    temp = float(point.get("temperature_c", 0.0) or 0.0)
    cloud_cover = float(point.get("cloud_cover_pct", 0.0) or 0.0)
    visibility = point.get("visibility_m")
    freezing_level = point.get("freezing_level_m")
    elevation = point.get("elevation_m")
    uv_index = point.get("uv_index")

    if precip > profile.max_precip_mm:
        risks.append("rain intensity is above the {} comfort threshold".format(profile.name.lower()))
    elif precip > 0.2:
        risks.append("measurable rain may affect comfort and footing")

    later_points = [p for p in all_points if p["time"] > point["time"]]
    if later_points:
        later_rain = max(float(p.get("precipitation_mm", 0.0) or 0.0) for p in later_points[:6])
        later_gust = max(float(p.get("wind_gust_kmh", 0.0) or 0.0) for p in later_points[:6])
        if later_rain >= max(0.5, precip + 0.3):
            risks.append("rain risk increases later in the day")
        if later_gust >= max(profile.max_gust_kmh * 0.8, gust + 8):
            risks.append("wind gusts increase after the selected window")

    if profile.key == "golf":
        if wind > profile.max_wind_kmh * 0.75:
            risks.append("wind may affect ball flight")
        if gust > profile.max_gust_kmh * 0.75:
            risks.append("gusts may make club selection inconsistent")
        if _score_ground_wetness(all_points[:4]) < 0.6:
            risks.append("recent rain may leave the course wet")
    elif profile.key == "tennis":
        if wind > profile.max_wind_kmh * 0.7:
            risks.append("wind may affect ball tosses and shot control")
        if gust > profile.max_gust_kmh * 0.7:
            risks.append("gusts may make serves inconsistent")
        if _score_threshold(
            sum(float(p.get("precipitation_mm", 0.0) or 0.0) for p in all_points[:4]),
            good_value=0.2,
            bad_value=2.0,
        ) < 0.6:
            risks.append("recent rain may leave courts slick")
    else:
        if gust > profile.max_gust_kmh * 0.65:
            risks.append("summit wind may be uncomfortable or exposed")
        if visibility is not None and float(visibility) < 8000:
            risks.append("low visibility may affect navigation or views")
        if cloud_cover >= 90 and (visibility is None or float(visibility) >= 8000):
            risks.append("heavy cloud cover may limit views even if visibility is good")
        if freezing_level is not None and elevation is not None and float(freezing_level) - float(elevation) < 300:
            risks.append("freezing level is close to the route elevation")

    if temp < profile.min_temp_c:
        risks.append("temperature is colder than the ideal range")
    elif temp > profile.max_temp_c:
        risks.append("temperature is warmer than the ideal range")

    if uv_index is not None and float(uv_index) >= 6.0:
        risks.append("UV exposure is high; use sun protection")

    return risks[:5]


def choose_best_window(forecast: List[dict], profile: ActivityProfile, target_time: datetime.datetime, window_hours: int = 4) -> dict:
    candidates = []
    for idx, point in enumerate(forecast):
        delta_hours = abs((point["time"] - target_time).total_seconds()) / 3600.0
        if delta_hours <= window_hours:
            context = forecast[max(0, idx - 3) : idx + 4]
            candidates.append({"point": point, "rating": rate_conditions(profile, point, context), "context": context})

    if not candidates:
        raise ValueError("No forecast data is available for the requested time range.")

    best = max(candidates, key=lambda item: (item["rating"]["score"], -abs((item["point"]["time"] - target_time).total_seconds())))
    selected = best["point"]
    best["risks"] = _risk_text(profile, selected, forecast)
    best["decision"] = decision_label(best["rating"]["score"])
    best["best_window"] = _format_window(selected["time"], duration_hours=window_hours)
    return best


def choose_requested_window(forecast: List[dict], profile: ActivityProfile, target_time: datetime.datetime, window_hours: int = 4) -> dict:
    if not forecast:
        raise ValueError("No forecast data is available.")

    nearest_idx = min(range(len(forecast)), key=lambda idx: abs((forecast[idx]["time"] - target_time).total_seconds()))
    point = forecast[nearest_idx]
    delta_hours = abs((point["time"] - target_time).total_seconds()) / 3600.0
    if delta_hours > 1.0:
        raise ValueError("No forecast data is available near the requested start time.")

    context = [
        forecast_point
        for forecast_point in forecast
        if point["time"] <= forecast_point["time"] <= point["time"] + datetime.timedelta(hours=window_hours)
    ]
    if not context:
        context = [point]

    rating = rate_conditions(profile, point, context)
    return {
        "point": point,
        "rating": rating,
        "context": context,
        "risks": _risk_text(profile, point, forecast),
        "decision": decision_label(rating["score"]),
        "best_window": _format_window(point["time"], duration_hours=window_hours),
    }


def _format_window(start: datetime.datetime, duration_hours: int = 4) -> str:
    end = start + datetime.timedelta(hours=duration_hours)
    return "{} - {}".format(_format_hour(start), _format_hour(end))


def _format_hour(value: datetime.datetime) -> str:
    hour = value.strftime("%I%p").lstrip("0")
    return hour.lower()


def build_recommendation(profile: ActivityProfile, point: dict, rating: dict, risks: Optional[List[str]] = None) -> str:
    score = rating["score"]
    risks = risks or []
    if score >= 75:
        lead = "Conditions are favorable."
    elif score >= 45:
        lead = "Conditions are usable, but plan around the main risks."
    else:
        lead = "Conditions are poor for this activity."

    if profile.key == "golf":
        action = "Book or keep the tee time" if score >= 75 else "Consider a different tee time"
    elif profile.key == "tennis":
        action = "Keep the court time" if score >= 75 else "Consider a different court time or indoor court"
    else:
        action = "Start early and bring layers" if score >= 75 else "Shorten the route or pick a lower-risk window"

    if risks:
        return "{} {}. Watch for {}.".format(lead, action, "; ".join(risks[:2]))
    return "{} {}.".format(lead, action)


def build_action_plan(profile: ActivityProfile, point: dict, rating: dict, risks: Optional[List[str]] = None, best_window: str = "") -> dict:
    risks = risks or []
    score = rating["score"]
    precip = float(point.get("precipitation_mm", 0.0) or 0.0)
    wind = float(point.get("wind_speed_kmh", 0.0) or 0.0)
    gust = float(point.get("wind_gust_kmh", wind) or wind)
    temp = float(point.get("temperature_c", 0.0) or 0.0)
    uv_index = point.get("uv_index")

    if score >= 75:
        primary = "Go during {}".format(best_window) if best_window else "Go during the selected window"
    elif score >= 45:
        primary = "Go only with adjustments"
    else:
        primary = "Reschedule or choose a safer indoor/shorter alternative"

    timing = []
    gear = []
    risk_mitigation = []

    if profile.key == "golf":
        timing.append("Keep the tee time inside {}".format(best_window) if best_window else "Keep the selected tee time")
        if wind > profile.max_wind_kmh * 0.65 or gust > profile.max_gust_kmh * 0.65:
            timing.append("Expect wind to affect club selection and ball flight")
            risk_mitigation.append("Choose lower ball flight, club up when hitting into wind, and avoid risky carry shots")
        if precip > 0.1:
            gear.append("Pack rain gloves, towel, waterproof layer, and extra socks")
            risk_mitigation.append("Watch for wet grips, slower greens, and plugged lies")
        if temp < profile.min_temp_c + 3:
            gear.append("Bring a light insulating layer for the first holes")
        if uv_index is not None and float(uv_index) >= 3:
            gear.append("Use sunscreen, sunglasses, and a brimmed hat")
        if score < 45:
            timing.append("Look for a later tee time with lower rain or wind")
    elif profile.key == "tennis":
        timing.append("Keep the court time inside {}".format(best_window) if best_window else "Keep the selected court time")
        if wind > profile.max_wind_kmh * 0.65 or gust > profile.max_gust_kmh * 0.65:
            timing.append("Expect wind to affect tosses, lobs, and high balls")
            risk_mitigation.append("Favor higher-margin shots and avoid overhitting into gusts")
        if precip > 0.05:
            gear.append("Bring a towel, extra grip tape, and shoes with reliable traction")
            risk_mitigation.append("Check court surface for slick spots before full-speed movement")
        if temp > profile.max_temp_c - 3:
            gear.append("Bring extra water and cooling towel")
        elif temp < profile.min_temp_c + 3:
            gear.append("Bring a warm-up layer for changeovers")
        if uv_index is not None and float(uv_index) >= 3:
            gear.append("Use sunscreen, sunglasses, and a brimmed hat")
        if score < 45:
            timing.append("Look for a drier, calmer court time or an indoor court")
    else:
        timing.append("Start at the beginning of {}".format(best_window) if best_window else "Start at the selected time")
        if gust > profile.max_gust_kmh * 0.65:
            timing.append("Avoid exposed ridges near the windiest part of the window")
            risk_mitigation.append("Turn around early if gusts make balance difficult")
        if precip > 0.2:
            gear.append("Bring waterproof shell, traction-friendly shoes, and a dry layer")
            risk_mitigation.append("Prefer a shorter route if trail surfaces are slick")
        if temp < profile.min_temp_c + 3:
            gear.append("Bring warm layers, gloves, and a wind shell")
        if uv_index is not None and float(uv_index) >= 3:
            gear.append("Use sunscreen, sunglasses, and a hat; reapply during longer hikes")
        if point.get("visibility_m") is not None and float(point["visibility_m"]) < 8000:
            gear.append("Carry offline map/navigation and a headlamp")
            risk_mitigation.append("Stay off complex route-finding terrain if visibility drops")
        if score < 45:
            timing.append("Pick a lower-elevation or shorter route instead")

    if not gear:
        gear.append("Standard activity gear is enough for the selected window")
    if not risk_mitigation and risks:
        risk_mitigation.extend(risks[:2])
    if not risk_mitigation:
        risk_mitigation.append("Recheck the forecast before leaving")

    return {
        "primary_action": primary,
        "timing": timing[:3],
        "gear": gear[:4],
        "risk_mitigation": risk_mitigation[:4],
    }
