from __future__ import annotations

import datetime
import os
from typing import Dict, List, Optional

import requests

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
OPENWEATHER_URL = "https://api.openweathermap.org/data/3.0/onecall"
NOAA_POINTS_URL = "https://api.weather.gov/points/{lat},{lon}"
REQUEST_TIMEOUT_SECONDS = 12


def _safe_get(values: List[object], idx: int, default: object = None) -> object:
    if idx >= len(values):
        return default
    return values[idx]


def _build_forecast_point(time_str: str, hourly: dict, idx: int, location: Optional[dict] = None) -> dict:
    location = location or {}
    wind_speed = _safe_get(hourly.get("wind_speed_10m", hourly.get("windspeed_10m", [])), idx, 0.0)
    return {
        "time": datetime.datetime.fromisoformat(time_str),
        "temperature_c": _safe_get(hourly.get("temperature_2m", []), idx, 0.0),
        "precipitation_mm": _safe_get(hourly.get("precipitation", []), idx, 0.0),
        "precipitation_probability_pct": _safe_get(hourly.get("precipitation_probability", []), idx, None),
        "cloud_cover_pct": _safe_get(hourly.get("cloud_cover", hourly.get("cloudcover", [])), idx, 0.0),
        "wind_speed_kmh": wind_speed,
        "wind_gust_kmh": _safe_get(hourly.get("wind_gusts_10m", []), idx, wind_speed),
        "humidity_pct": _safe_get(hourly.get("relative_humidity_2m", hourly.get("relativehumidity_2m", [])), idx, 0.0),
        "uv_index": _safe_get(hourly.get("uv_index", []), idx, None),
        "uv_index_clear_sky": _safe_get(hourly.get("uv_index_clear_sky", []), idx, None),
        "visibility_m": _safe_get(hourly.get("visibility", []), idx, None),
        "freezing_level_m": _safe_get(hourly.get("freezing_level_height", []), idx, None),
        "elevation_m": location.get("elevation_m"),
        "terrain": location.get("terrain"),
        "source": "open-meteo",
    }


def get_hourly_forecast(latitude: float, longitude: float, timezone: str, start_date: str, end_date: str, location: Optional[dict] = None) -> List[dict]:
    """Fetch hourly forecast data from Open-Meteo.

    Open-Meteo keeps the MVP runnable without a weather API key. OpenWeather is
    supported separately as an optional enrichment source.
    """
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": ",".join(
            [
                "temperature_2m",
                "precipitation",
                "precipitation_probability",
                "cloud_cover",
                "wind_speed_10m",
                "wind_gusts_10m",
                "relative_humidity_2m",
                "uv_index",
                "uv_index_clear_sky",
                "visibility",
                "freezing_level_height",
            ]
        ),
        "timezone": timezone,
        "start_date": start_date,
        "end_date": end_date,
    }
    response = requests.get(OPEN_METEO_URL, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    data = response.json()

    hourly = data.get("hourly", {})
    times = hourly.get("time", [])
    points = []
    for idx, time_str in enumerate(times):
        points.append(_build_forecast_point(time_str, hourly, idx, location=location))
    return points


def get_openweather_forecast(latitude: float, longitude: float, api_key: Optional[str] = None) -> Optional[dict]:
    """Return a raw OpenWeather One Call response when an API key is configured."""
    api_key = api_key or os.getenv("OPENWEATHER_API_KEY")
    if not api_key:
        return None

    params = {
        "lat": latitude,
        "lon": longitude,
        "appid": api_key,
        "units": "metric",
        "exclude": "minutely,daily",
    }
    response = requests.get(OPENWEATHER_URL, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def get_noaa_alerts(latitude: float, longitude: float) -> List[dict]:
    """Fetch active NOAA alerts for a US point.

    The weather.gov API requires a User-Agent. It may not cover every point; in
    that case the MVP degrades to an empty alert list.
    """
    headers = {"User-Agent": "weather-agent-mvp/0.1 (local development)"}
    try:
        point_response = requests.get(
            NOAA_POINTS_URL.format(lat=round(latitude, 4), lon=round(longitude, 4)),
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if point_response.status_code >= 400:
            return []
        point_data = point_response.json()
        forecast_office = point_data.get("properties", {}).get("cwa")
        zone_url = point_data.get("properties", {}).get("forecastZone")
        if not forecast_office and not zone_url:
            return []

        alerts_url = "https://api.weather.gov/alerts/active"
        params: Dict[str, str] = {}
        if zone_url:
            params["zone"] = zone_url.rsplit("/", 1)[-1]
        elif forecast_office:
            params["area"] = forecast_office

        alert_response = requests.get(alerts_url, headers=headers, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
        if alert_response.status_code >= 400:
            return []
        features = alert_response.json().get("features", [])
        return [
            {
                "event": item.get("properties", {}).get("event"),
                "severity": item.get("properties", {}).get("severity"),
                "headline": item.get("properties", {}).get("headline"),
            }
            for item in features
            if item.get("properties")
        ]
    except requests.RequestException:
        return []


def aggregate_weather(location: dict, start_date: str, end_date: str) -> dict:
    forecast = get_hourly_forecast(
        latitude=location["latitude"],
        longitude=location["longitude"],
        timezone=location["timezone"],
        start_date=start_date,
        end_date=end_date,
        location=location,
    )
    openweather = None
    try:
        openweather = get_openweather_forecast(location["latitude"], location["longitude"])
    except requests.RequestException:
        openweather = None

    alerts = get_noaa_alerts(location["latitude"], location["longitude"])
    return {
        "hourly": forecast,
        "sources": {
            "forecast": "open-meteo",
            "openweather": "configured" if openweather else "not_configured_or_unavailable",
            "noaa_alerts": "available" if alerts else "none",
        },
        "openweather": openweather,
        "alerts": alerts,
    }


def select_nearest_hours(forecast: List[dict], target: datetime.datetime, window_hours: int = 4) -> List[dict]:
    nearest = []
    for point in forecast:
        delta_hours = abs((point["time"] - target).total_seconds()) / 3600.0
        if delta_hours <= window_hours:
            nearest.append(point)
    return sorted(nearest, key=lambda p: abs((p["time"] - target).total_seconds()))
