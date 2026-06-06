from __future__ import annotations

import datetime
import logging
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional

from .activity import ACTIVITY_PROFILES, build_action_plan, choose_requested_window, normalize_activity
from .cache import find_or_create_destination, get_cached_weather, list_destination_records, log_search_event, normalize_destination_name, store_weather_cache, timed_event
from .forecast import aggregate_weather
from .geocode import geocode_place
from .i18n import localize_result, normalize_language
from .locations import list_known_locations
from .recommendation import generate_recommendation


LOGGER = logging.getLogger(__name__)
HEATMAP_MAX_WORKERS = 6
NEARBY_MAX_DISTANCE_KM = 250.0


WEEKDAYS = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

DAYPART_HOURS = {
    "morning": 8,
    "noon": 12,
    "afternoon": 14,
    "evening": 18,
    "night": 20,
    "tonight": 20,
}

MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

DATE_WITH_TIME_RE = re.compile(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ t,]+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")
US_DATE_WITH_TIME_RE = re.compile(r"\b(\d{1,2})[-/](\d{1,2})(?:[-/](\d{2,4}))?[ t,]+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")
MONTH_DATE_WITH_TIME_RE = re.compile(
    r"\b("
    + "|".join(MONTHS)
    + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?(?:\s+at)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b"
)
TIME_RE = re.compile(r"\b(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")


def _normalize_year(year: Optional[str], now: datetime.datetime) -> int:
    if not year:
        return now.year
    value = int(year)
    return 2000 + value if value < 100 else value


def _parse_clock(hour_text: str, minute_text: Optional[str], suffix: Optional[str], source: str) -> datetime.time:
    hour = int(hour_text)
    minute = int(minute_text or 0)
    if suffix == "pm" and hour < 12:
        hour += 12
    if suffix == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        raise ValueError("Invalid time in '{}'. Use a time like '4:00 PM'.".format(source))
    return datetime.time(hour=hour, minute=minute)


def _snap_to_half_hour(value: datetime.datetime) -> datetime.datetime:
    minute = value.minute
    if minute < 15:
        snapped = value.replace(minute=0, second=0, microsecond=0)
    elif minute < 45:
        snapped = value.replace(minute=30, second=0, microsecond=0)
    else:
        snapped = value.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)
    return snapped


def _future_date(month: int, day: int, year: int, now: datetime.datetime) -> datetime.date:
    target = datetime.date(year, month, day)
    if target < now.date() and year == now.year:
        target = datetime.date(year + 1, month, day)
    return target


def parse_target_datetime(value: str, now: Optional[datetime.datetime] = None) -> datetime.datetime:
    if not value or not value.strip():
        raise ValueError("Target time is required.")

    text = value.strip().lower()
    text = re.sub(r"\s+", " ", text)
    now = now or datetime.datetime.now()

    try:
        return _snap_to_half_hour(datetime.datetime.fromisoformat(text).replace(tzinfo=None))
    except ValueError:
        pass

    date_time_match = DATE_WITH_TIME_RE.search(text)
    if date_time_match:
        target_date = datetime.date(int(date_time_match.group(1)), int(date_time_match.group(2)), int(date_time_match.group(3)))
        target_time = _parse_clock(date_time_match.group(4), date_time_match.group(5), date_time_match.group(6), value)
        return _snap_to_half_hour(datetime.datetime.combine(target_date, target_time))

    us_date_match = US_DATE_WITH_TIME_RE.search(text)
    if us_date_match:
        year = _normalize_year(us_date_match.group(3), now)
        target_date = _future_date(int(us_date_match.group(1)), int(us_date_match.group(2)), year, now)
        target_time = _parse_clock(us_date_match.group(4), us_date_match.group(5), us_date_match.group(6), value)
        return _snap_to_half_hour(datetime.datetime.combine(target_date, target_time))

    month_date_match = MONTH_DATE_WITH_TIME_RE.search(text)
    if month_date_match:
        month = MONTHS[month_date_match.group(1)]
        year = _normalize_year(month_date_match.group(3), now)
        target_date = _future_date(month, int(month_date_match.group(2)), year, now)
        target_time = _parse_clock(month_date_match.group(4), month_date_match.group(5), month_date_match.group(6), value)
        return _snap_to_half_hour(datetime.datetime.combine(target_date, target_time))

    hour = 9
    for daypart, daypart_hour in DAYPART_HOURS.items():
        if daypart in text:
            hour = daypart_hour
            break

    time_match = TIME_RE.search(text)
    minute = 0
    if time_match:
        parsed_time = _parse_clock(time_match.group(1), time_match.group(2), time_match.group(3), value)
        hour = parsed_time.hour
        minute = parsed_time.minute

    if "tomorrow" in text or "tmr" in text:
        target_date = now.date() + datetime.timedelta(days=1)
    elif "today" in text:
        target_date = now.date()
    else:
        target_weekday = None
        for name, weekday in WEEKDAYS.items():
            if name in text:
                target_weekday = weekday
                break
        if target_weekday is None:
            if time_match:
                target_date = now.date()
                candidate = datetime.datetime.combine(target_date, datetime.time(hour=hour, minute=minute))
                if candidate <= now:
                    candidate += datetime.timedelta(days=1)
                return _snap_to_half_hour(candidate)
            raise ValueError("Use a date/time like '2026-05-17 9am', '5/17 9', or a simple phrase like 'tomorrow morning'.")
        days_ahead = (target_weekday - now.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        target_date = now.date() + datetime.timedelta(days=days_ahead)

    return _snap_to_half_hour(datetime.datetime.combine(target_date, datetime.time(hour=hour, minute=minute)))


def _serialize_point(point: dict) -> dict:
    serialized = dict(point)
    if isinstance(serialized.get("time"), datetime.datetime):
        serialized["time"] = serialized["time"].isoformat()
    return serialized


def _serialize_timeline(forecast: List[dict], start_time: datetime.datetime, duration_hours: int) -> List[dict]:
    end_time = start_time + datetime.timedelta(hours=duration_hours)
    points = []
    for point in forecast:
        point_time = point["time"]
        if start_time <= point_time <= end_time:
            points.append(
                {
                    "time": point_time.isoformat(),
                    "temperature_c": point.get("temperature_c"),
                    "precipitation_mm": point.get("precipitation_mm"),
                    "precipitation_probability_pct": point.get("precipitation_probability_pct"),
                    "wind_speed_kmh": point.get("wind_speed_kmh"),
                    "wind_gust_kmh": point.get("wind_gust_kmh"),
                    "cloud_cover_pct": point.get("cloud_cover_pct"),
                    "humidity_pct": point.get("humidity_pct"),
                    "uv_index": point.get("uv_index"),
                    "uv_index_clear_sky": point.get("uv_index_clear_sky"),
                }
            )
    return points


def _score_location_match(location: dict, activity_key: str) -> Optional[str]:
    category = location.get("category")
    if category and category not in ("general", activity_key):
        return "This location is tagged as {}, but the requested activity is {}.".format(category, activity_key)
    return None


def _forecast_range(target_time: datetime.datetime) -> tuple[str, str, datetime.datetime, datetime.datetime]:
    start_date = target_time.date() - datetime.timedelta(days=1)
    end_date = target_time.date() + datetime.timedelta(days=1)
    return (
        start_date.isoformat(),
        end_date.isoformat(),
        datetime.datetime.combine(start_date, datetime.time.min),
        datetime.datetime.combine(end_date, datetime.time.max),
    )


def _resolve_destination(location_query: str) -> tuple[dict, bool]:
    return find_or_create_destination(location_query, geocode_place)


def _aggregate_weather_with_cache(location: dict, target_time: datetime.datetime) -> dict:
    start, end, forecast_start, forecast_end = _forecast_range(target_time)
    cached = get_cached_weather(location.get("id"), "open-meteo", forecast_start)
    if cached:
        LOGGER.info("weather_cache_hit", extra={"destination": location.get("name")})
        return cached

    LOGGER.info("weather_cache_miss", extra={"destination": location.get("name")})
    finish_provider = timed_event("weather_provider_request", destination=location.get("name"), provider="open-meteo")
    weather = aggregate_weather(location, start, end)
    finish_provider()
    weather.setdefault("sources", {})
    weather["sources"]["cached"] = False
    store_weather_cache(location.get("id"), "open-meteo", forecast_start, forecast_end, weather)
    return weather


def warm_weather_cache(location_query: str, target_time_text: str) -> dict:
    target_time = parse_target_datetime(target_time_text)
    location, destination_cached = _resolve_destination(location_query)
    weather = _aggregate_weather_with_cache(location, target_time)
    return {
        "location": location,
        "destination_cache_hit": destination_cached,
        "weather_cache_hit": bool(weather.get("sources", {}).get("cached")),
    }


def plan_activity(location_query: str, target_time_text: str, activity_text: str, window_hours: int = 4, endpoint: str = "plan", lang: str = "en") -> dict:
    started = time.perf_counter()
    finish_request = timed_event("forecast_request", destination=location_query, activityType=activity_text)
    activity_key = normalize_activity(activity_text)
    profile = ACTIVITY_PROFILES[activity_key]
    target_time = parse_target_datetime(target_time_text)
    location, destination_cached = _resolve_destination(location_query)
    weather = _aggregate_weather_with_cache(location, target_time)

    best = choose_requested_window(weather["hourly"], profile, target_time, window_hours=window_hours)
    selected = dict(best["point"])
    selected["decision"] = best["decision"]

    risks: List[str] = list(best.get("risks", []))
    location_warning = _score_location_match(location, activity_key)
    if location_warning:
        risks.append(location_warning)
    for alert in weather.get("alerts", []):
        if alert.get("event"):
            risks.append("NOAA alert: {}".format(alert["event"]))

    language = normalize_language(lang)
    localized_risks = [localize_result({"risks": [risk]}, language)["risks"][0] for risk in risks] if language == "zh" else risks
    recommendation = generate_recommendation(
        profile,
        location,
        selected,
        best["rating"],
        localized_risks,
        weather.get("alerts"),
        lang=language,
        forecast_window=best.get("context"),
    )
    action_plan = build_action_plan(profile, selected, best["rating"], risks, best["best_window"])

    response = {
        "activity": activity_key,
        "location": {
            "id": location.get("id"),
            "name": location.get("name"),
            "admin1": location.get("admin1"),
            "country": location.get("country"),
            "latitude": location.get("latitude"),
            "longitude": location.get("longitude"),
            "timezone": location.get("timezone"),
            "resolver": location.get("resolver"),
            "category": location.get("category"),
        },
        "requested_time": target_time.isoformat(),
        "score": best["rating"]["score"],
        "decision": best["decision"],
        "best_window": best["best_window"],
        "selected_time": selected["time"].isoformat(),
        "risks": risks[:6],
        "recommendation": recommendation,
        "action_plan": action_plan,
        "weather": _serialize_point(best["point"]),
        "timeline": _serialize_timeline(weather["hourly"], selected["time"], window_hours),
        "component_scores": best["rating"]["component_scores"],
        "sources": weather["sources"],
    }
    weather_cache_hit = bool(weather.get("sources", {}).get("cached"))
    duration_ms = round((time.perf_counter() - started) * 1000)
    finish_request(cacheHit=weather_cache_hit, destinationCacheHit=destination_cached)
    log_search_event(
        {
            "destination_id": location.get("id"),
            "raw_destination": location_query,
            "normalized_destination": normalize_destination_name(location_query),
            "activity_type": activity_key,
            "requested_start": target_time,
            "requested_end": target_time + datetime.timedelta(hours=window_hours),
            "window_hours": window_hours,
            "endpoint": endpoint,
            "destination_cache_hit": destination_cached,
            "weather_cache_hit": weather_cache_hit,
            "decision": best["decision"],
            "score": best["rating"]["score"],
            "success": True,
            "duration_ms": duration_ms,
        }
    )
    return localize_result(response, language)


def forecast_api_response(destination: str, activity_type: str, start_time: str, end_time: Optional[str] = None, lang: str = "en") -> dict:
    window_hours = 4
    if end_time:
        requested_start = parse_target_datetime(start_time).replace(tzinfo=None)
        requested_end = parse_target_datetime(end_time).replace(tzinfo=None)
        window_hours = max(1, min(12, int((requested_end - requested_start).total_seconds() // 3600) or 1))
    result = plan_activity(destination, start_time, activity_type, window_hours=window_hours, endpoint="api_forecast", lang=lang)

    location = result["location"]
    cached = bool(result.get("sources", {}).get("cached"))
    return {
        "destination": {
            "id": location.get("id"),
            "displayName": location.get("name"),
            "latitude": location.get("latitude"),
            "longitude": location.get("longitude"),
            "timezone": location.get("timezone"),
        },
        "forecast": {
            "source": result.get("sources", {}).get("forecast", "open-meteo"),
            "cached": cached,
            "updatedAt": result.get("sources", {}).get("cache_updated_at"),
        },
        "risk": {
            "activityType": result["activity"],
            "riskScore": result["score"],
            "riskLevel": result["decision"],
            "recommendation": result["recommendation"],
        },
    }


def _distance_km(origin: dict, destination: dict) -> float:
    lat1 = math.radians(float(origin["latitude"]))
    lon1 = math.radians(float(origin["longitude"]))
    lat2 = math.radians(float(destination["latitude"]))
    lon2 = math.radians(float(destination["longitude"]))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    value = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    value = min(1.0, max(0.0, value))
    return 6371.0 * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def _destination_record_to_location(record: dict) -> dict:
    place_type = record.get("place_type") or "general"
    return {
        "id": record.get("id"),
        "name": record.get("display_name") or record.get("input_name"),
        "category": place_type,
        "latitude": record.get("latitude"),
        "longitude": record.get("longitude"),
        "timezone": record.get("timezone") or "UTC",
        "admin1": record.get("region"),
        "country": record.get("country"),
        "city": record.get("city"),
        "state": record.get("state"),
        "terrain": "mountain" if place_type == "hiking" else "general",
        "resolver": record.get("geocoding_provider") or "destination_registry",
    }


def _nearby_activity_locations(center: dict, activity_key: str, limit: int = 12) -> list[dict]:
    records = list_destination_records(limit=3000)
    candidates = []
    seen = set()
    for record in records:
        if record.get("place_type") != activity_key:
            continue
        if record.get("latitude") is None or record.get("longitude") is None:
            continue
        location = _destination_record_to_location(record)
        key = (
            normalize_destination_name(location.get("name") or ""),
            round(float(location["latitude"]), 4),
            round(float(location["longitude"]), 4),
        )
        if key in seen:
            continue
        seen.add(key)
        location["distance_km"] = round(_distance_km(center, location), 1)
        candidates.append(location)

    if candidates:
        sorted_candidates = sorted(candidates, key=lambda item: item["distance_km"])
        nearby = [item for item in sorted_candidates if float(item["distance_km"]) <= NEARBY_MAX_DISTANCE_KM]
        return (nearby or sorted_candidates)[:limit]

    fallback = []
    for location in list_known_locations():
        if location.get("category") != activity_key:
            continue
        item = dict(location)
        item["distance_km"] = round(_distance_km(center, item), 1)
        fallback.append(item)
    return sorted(fallback, key=lambda item: item["distance_km"])[:limit]


def nearby_activity_locations_response(location_query: str, activity_text: str, limit: int = 12) -> dict:
    activity_key = normalize_activity(activity_text)
    center = _resolve_destination(location_query)[0] if location_query else {"name": "Seattle", "latitude": 47.6062, "longitude": -122.3321}
    locations = _nearby_activity_locations(center, activity_key, limit=limit)
    return {
        "activity": activity_key,
        "count": len(locations),
        "center": {
            "name": center.get("name"),
            "latitude": center.get("latitude"),
            "longitude": center.get("longitude"),
        },
        "points": [
            {
                "name": location["name"],
                "category": location.get("category"),
                "latitude": location.get("latitude"),
                "longitude": location.get("longitude"),
                "distance_km": location.get("distance_km"),
            }
            for location in locations
        ],
    }


def _score_heatmap_location(location: dict, profile, target_time: datetime.datetime, window_hours: int) -> dict:
    weather = _aggregate_weather_with_cache(location, target_time)
    best = choose_requested_window(weather["hourly"], profile, target_time, window_hours=window_hours)
    selected = best["point"]
    return {
        "name": location["name"],
        "category": location["category"],
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "distance_km": location.get("distance_km"),
        "score": best["rating"]["score"],
        "decision": best["decision"],
        "best_window": best["best_window"],
        "selected_time": selected["time"].isoformat(),
        "temperature_c": selected.get("temperature_c"),
        "precipitation_mm": selected.get("precipitation_mm"),
        "wind_speed_kmh": selected.get("wind_speed_kmh"),
        "wind_gust_kmh": selected.get("wind_gust_kmh"),
        "risks": best.get("risks", [])[:3],
        "cached": bool(weather.get("sources", {}).get("cached")),
    }


def score_location_heatmap(target_time_text: str, activity_text: str, window_hours: int = 4, location_query: Optional[str] = None) -> dict:
    activity_key = normalize_activity(activity_text)
    profile = ACTIVITY_PROFILES[activity_key]
    target_time = parse_target_datetime(target_time_text)
    center = _resolve_destination(location_query)[0] if location_query else {"name": "Seattle", "latitude": 47.6062, "longitude": -122.3321}
    locations = _nearby_activity_locations(center, activity_key)

    points = []
    workers = max(1, min(HEATMAP_MAX_WORKERS, len(locations) or 1))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_location = {
            executor.submit(_score_heatmap_location, location, profile, target_time, window_hours): location
            for location in locations
        }
        for future in as_completed(future_to_location):
            location = future_to_location[future]
            try:
                points.append(future.result())
            except Exception as exc:
                points.append(
                    {
                        "name": location["name"],
                        "category": location["category"],
                        "latitude": location["latitude"],
                        "longitude": location["longitude"],
                        "distance_km": location.get("distance_km"),
                        "error": str(exc),
                    }
                )

    valid_scores = [point["score"] for point in points if "score" in point]
    return {
        "activity": activity_key,
        "requested_time": target_time.isoformat(),
        "count": len(points),
        "average_score": round(sum(valid_scores) / len(valid_scores), 1) if valid_scores else None,
        "center": {
            "name": center.get("name"),
            "latitude": center.get("latitude"),
            "longitude": center.get("longitude"),
        },
        "points": sorted(points, key=lambda item: item.get("distance_km", 9999)),
    }
