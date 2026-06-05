from __future__ import annotations

import datetime
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Optional
from urllib.parse import urlencode

import requests

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional local convenience
    load_dotenv = None

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - optional production dependency
    psycopg = None
    dict_row = None


LOGGER = logging.getLogger(__name__)
SCHEMA_PATH = Path(__file__).resolve().parent.parent.joinpath("migrations", "20260519183000_weather-cache.sql")
INSFORGE_TIMEOUT_SECONDS = 12

if load_dotenv:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(PROJECT_ROOT / ".env.local", override=True)


def normalize_destination_name(input_name: str) -> str:
    return re.sub(r"\s+", " ", (input_name or "").strip().lower())


def get_forecast_cache_ttl_minutes(hours_until_forecast: float) -> int:
    if hours_until_forecast <= 6:
        return 30
    if hours_until_forecast <= 24:
        return 60
    if hours_until_forecast <= 72:
        return 180
    if hours_until_forecast <= 168:
        return 720
    return 1440


def _database_url() -> Optional[str]:
    return os.getenv("DATABASE_URL")


def cache_enabled() -> bool:
    return bool((_database_url() and psycopg) or _insforge_configured())


def _insforge_api_url() -> Optional[str]:
    return os.getenv("INSFORGE_API_URL") or os.getenv("INSFORGE_BASE_URL")


def _insforge_api_key() -> Optional[str]:
    return os.getenv("INSFORGE_API_KEY") or os.getenv("API_KEY")


def _insforge_configured() -> bool:
    return bool(_insforge_api_url() and _insforge_api_key())


def _insforge_headers() -> dict:
    return {
        "Authorization": "Bearer {}".format(_insforge_api_key()),
        "Content-Type": "application/json",
    }


def _insforge_request(method: str, path: str, **kwargs: object) -> dict:
    base_url = (_insforge_api_url() or "").rstrip("/")
    response = requests.request(
        method,
        "{}{}".format(base_url, path),
        headers=_insforge_headers(),
        timeout=INSFORGE_TIMEOUT_SECONDS,
        **kwargs,
    )
    response.raise_for_status()
    return response.json() if response.content else {}


def _records_path(table: str, params: Optional[dict] = None) -> str:
    query = "?{}".format(urlencode(params)) if params else ""
    return "/api/database/records/{}{}".format(table, query)


def _records_from_payload(payload: object) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        data = payload.get("data")
        return data if isinstance(data, list) else []
    return []


@contextmanager
def db_connection() -> Iterator:
    if not cache_enabled():
        raise RuntimeError("DATABASE_URL is not configured or psycopg is not installed.")
    assert psycopg is not None
    with psycopg.connect(_database_url(), row_factory=dict_row) as conn:
        yield conn


def init_cache_schema() -> bool:
    if _insforge_configured() and not _database_url():
        LOGGER.info("cache_schema_skipped", extra={"reason": "insforge_rest_schema_managed_by_migration"})
        return False
    if not cache_enabled():
        LOGGER.info("cache_schema_skipped", extra={"reason": "database_not_configured"})
        return False
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    return True


def _json_default(value: object) -> str:
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    raise TypeError("Object of type {} is not JSON serializable".format(type(value).__name__))


def _to_json(value: dict) -> str:
    return json.dumps(value, default=_json_default)


def _from_json(value: object) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return json.loads(value)
    return dict(value or {})


def _restore_weather(payload: dict) -> dict:
    weather = _from_json(payload)
    for point in weather.get("hourly", []):
        if isinstance(point.get("time"), str):
            point["time"] = datetime.datetime.fromisoformat(point["time"])
    return weather


def _destination_from_row(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "name": row.get("display_name") or row.get("input_name"),
        "category": row.get("place_type") or "general",
        "country": row.get("country"),
        "latitude": row.get("latitude"),
        "longitude": row.get("longitude"),
        "timezone": row.get("timezone") or "UTC",
        "admin1": row.get("region"),
        "city": row.get("city"),
        "state": row.get("state"),
        "terrain": "general",
        "resolver": row.get("geocoding_provider") or "cache",
    }


def upsert_destination_records(records: list[dict]) -> tuple[int, int, int]:
    """Insert or update destination records.

    The destination registry is activity-neutral. `place_type` can be `golf`,
    `hiking`, `park`, `beach`, or another future activity/location class.
    """
    if not records or not _insforge_configured():
        return (0, 0, len(records))

    inserted = 0
    updated = 0
    skipped = 0
    for record in records:
        provider_place_id = record.get("provider_place_id")
        normalized = normalize_destination_name(record.get("normalized_name") or record.get("input_name") or "")
        if not normalized or not record.get("latitude") or not record.get("longitude"):
            skipped += 1
            continue
        payload = dict(record)
        payload["normalized_name"] = normalized

        try:
            existing = []
            if provider_place_id:
                existing = _records_from_payload(
                    _insforge_request(
                        "GET",
                        _records_path("destinations", {"provider_place_id": "eq.{}".format(provider_place_id), "limit": "1"}),
                    )
                )
            if not existing:
                existing = _records_from_payload(
                    _insforge_request(
                        "GET",
                        _records_path("destinations", {"normalized_name": "eq.{}".format(normalized), "limit": "1"}),
                    )
                )

            if existing:
                target_id = existing[0]["id"]
                update_payload = {**payload, "updated_at": datetime.datetime.now().isoformat()}
                _insforge_request(
                    "PATCH",
                    _records_path("destinations", {"id": "eq.{}".format(target_id)}),
                    data=json.dumps(update_payload, default=_json_default),
                )
                updated += 1
            else:
                _insforge_request("POST", _records_path("destinations"), data=json.dumps([payload], default=_json_default))
                inserted += 1
        except Exception:
            LOGGER.exception("destination_upsert_failure", extra={"destination": normalized})
            skipped += 1

    return inserted, updated, skipped


def log_search_event(event: dict) -> bool:
    payload = {
        "destination_id": event.get("destination_id"),
        "raw_destination": event.get("raw_destination") or "",
        "normalized_destination": normalize_destination_name(event.get("normalized_destination") or event.get("raw_destination") or ""),
        "activity_type": event.get("activity_type"),
        "requested_start": _iso_or_none(event.get("requested_start")),
        "requested_end": _iso_or_none(event.get("requested_end")),
        "window_hours": event.get("window_hours"),
        "endpoint": event.get("endpoint"),
        "destination_cache_hit": event.get("destination_cache_hit"),
        "weather_cache_hit": event.get("weather_cache_hit"),
        "decision": event.get("decision"),
        "score": event.get("score"),
        "success": event.get("success", True),
        "error_message": event.get("error_message"),
        "duration_ms": event.get("duration_ms"),
    }
    try:
        if _insforge_configured() and not _database_url():
            _insforge_request("POST", _records_path("search_events"), data=json.dumps([payload], default=_json_default))
            return True
        if _database_url() and psycopg:
            with db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO search_events (
                          destination_id, raw_destination, normalized_destination, activity_type,
                          requested_start, requested_end, window_hours, endpoint,
                          destination_cache_hit, weather_cache_hit, decision, score,
                          success, error_message, duration_ms
                        )
                        VALUES (
                          %(destination_id)s, %(raw_destination)s, %(normalized_destination)s, %(activity_type)s,
                          %(requested_start)s, %(requested_end)s, %(window_hours)s, %(endpoint)s,
                          %(destination_cache_hit)s, %(weather_cache_hit)s, %(decision)s, %(score)s,
                          %(success)s, %(error_message)s, %(duration_ms)s
                        )
                        """,
                        payload,
                    )
                conn.commit()
            return True
    except Exception:
        LOGGER.exception("search_event_write_failure", extra={"destination": payload.get("normalized_destination")})
    return False


def log_user_feedback(feedback: dict) -> bool:
    payload = {
        "feedback_type": feedback.get("feedback_type") or "general",
        "message": (feedback.get("message") or "").strip(),
        "email": (feedback.get("email") or "").strip() or None,
        "rating": feedback.get("rating"),
        "location": (feedback.get("location") or "").strip() or None,
        "activity_type": feedback.get("activity") or feedback.get("activity_type"),
        "requested_time": (feedback.get("time") or feedback.get("requested_time") or "").strip() or None,
        "window_hours": feedback.get("window_hours"),
        "page_url": (feedback.get("page_url") or "").strip() or None,
        "user_agent": (feedback.get("user_agent") or "").strip() or None,
    }
    if not payload["message"]:
        return False
    try:
        if _insforge_configured() and not _database_url():
            _insforge_request("POST", _records_path("user_feedback"), data=json.dumps([payload], default=_json_default))
            return True
        if _database_url() and psycopg:
            with db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO user_feedback (
                          feedback_type, message, email, rating, location, activity_type,
                          requested_time, window_hours, page_url, user_agent
                        )
                        VALUES (
                          %(feedback_type)s, %(message)s, %(email)s, %(rating)s, %(location)s, %(activity_type)s,
                          %(requested_time)s, %(window_hours)s, %(page_url)s, %(user_agent)s
                        )
                        """,
                        payload,
                    )
                conn.commit()
            return True
    except Exception:
        LOGGER.exception("user_feedback_write_failure")
    return False


def _iso_or_none(value: object) -> Optional[str]:
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if value is None:
        return None
    return str(value)


def list_destination_records(limit: int = 1000) -> list[dict]:
    columns = (
        "id,input_name,normalized_name,display_name,place_type,latitude,longitude,"
        "country,region,city,state,timezone,geocoding_provider,provider_place_id,updated_at"
    )
    safe_limit = max(1, min(int(limit or 1000), 5000))
    try:
        if _insforge_configured() and not _database_url():
            records = []
            page_size = min(safe_limit, 1000)
            for offset in range(0, safe_limit, page_size):
                payload = _insforge_request(
                    "GET",
                    _records_path(
                        "destinations",
                        {
                            "select": columns,
                            "limit": str(min(page_size, safe_limit - offset)),
                            "offset": str(offset),
                            "order": "updated_at.desc",
                        },
                    ),
                )
                page = _records_from_payload(payload)
                records.extend(dict(row) for row in page)
                if len(page) < page_size:
                    break
            return records
        if _database_url() and psycopg:
            with db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, input_name, normalized_name, display_name, place_type, latitude, longitude,
                               country, region, city, state, timezone, geocoding_provider,
                               provider_place_id, updated_at
                        FROM destinations
                        ORDER BY updated_at DESC
                        LIMIT %s
                        """,
                        (safe_limit,),
                    )
                    return [dict(row) for row in cur.fetchall()]
    except Exception:
        LOGGER.exception("destination_list_failure")
    return []


def find_or_create_destination(input_name: str, geocode: Callable[[str], dict]) -> tuple[dict, bool]:
    normalized = normalize_destination_name(input_name)
    if not normalized:
        raise ValueError("Destination is required.")

    if not cache_enabled():
        return geocode(input_name), False

    if _insforge_configured() and not _database_url():
        return _find_or_create_destination_insforge(input_name, normalized, geocode)

    try:
        init_cache_schema()
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM destinations WHERE normalized_name = %s ORDER BY updated_at DESC LIMIT 1",
                    (normalized,),
                )
                row = cur.fetchone()
                if row:
                    LOGGER.info("destination_cache_hit", extra={"destination": normalized})
                    return _destination_from_row(row), True

        LOGGER.info("destination_cache_miss", extra={"destination": normalized})
        location = geocode(input_name)
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO destinations (
                      input_name, normalized_name, display_name, place_type, latitude, longitude,
                      country, region, city, state, timezone, geocoding_provider, provider_place_id, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    RETURNING *
                    """,
                    (
                        input_name,
                        normalized,
                        location.get("name") or input_name,
                        location.get("category"),
                        location["latitude"],
                        location["longitude"],
                        location.get("country"),
                        location.get("admin1"),
                        location.get("city"),
                        location.get("state"),
                        location.get("timezone") or "UTC",
                        location.get("resolver"),
                        location.get("provider_place_id"),
                    ),
                )
                inserted = cur.fetchone()
            conn.commit()
        return _destination_from_row(inserted), False
    except Exception:
        LOGGER.exception("destination_cache_failure", extra={"destination": normalized})
        return geocode(input_name), False


def get_cached_weather(destination_id: Optional[str], provider: str, forecast_start: datetime.datetime) -> Optional[dict]:
    if not destination_id or not cache_enabled():
        return None
    if _insforge_configured() and not _database_url():
        return _get_cached_weather_insforge(destination_id, provider, forecast_start)
    try:
        init_cache_schema()
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, raw_weather_json, normalized_weather_json, updated_at
                    FROM weather_cache
                    WHERE destination_id = %s
                      AND provider = %s
                      AND forecast_start = %s
                      AND expires_at > NOW()
                    ORDER BY updated_at DESC
                    LIMIT 1
                    """,
                    (destination_id, provider, forecast_start),
                )
                row = cur.fetchone()
        if not row:
            return None
        weather = _restore_weather(row.get("normalized_weather_json") or row["raw_weather_json"])
        weather.setdefault("sources", {})
        weather["sources"]["cached"] = True
        weather["sources"]["cache_updated_at"] = row["updated_at"].isoformat()
        return weather
    except Exception:
        LOGGER.exception("weather_cache_read_failure", extra={"destination_id": destination_id})
        return None


def store_weather_cache(
    destination_id: Optional[str],
    provider: str,
    forecast_start: datetime.datetime,
    forecast_end: datetime.datetime,
    weather: dict,
) -> bool:
    if not destination_id or not cache_enabled():
        return False
    if _insforge_configured() and not _database_url():
        return _store_weather_cache_insforge(destination_id, provider, forecast_start, forecast_end, weather)
    hours_until = (forecast_start - datetime.datetime.now()).total_seconds() / 3600
    ttl = get_forecast_cache_ttl_minutes(hours_until)
    expires_at = datetime.datetime.now() + datetime.timedelta(minutes=ttl)
    try:
        init_cache_schema()
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO weather_cache (
                      destination_id, provider, forecast_start, forecast_end, raw_weather_json,
                      normalized_weather_json, expires_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, NOW())
                    """,
                    (
                        destination_id,
                        provider,
                        forecast_start,
                        forecast_end,
                        _to_json(weather),
                        _to_json(weather),
                        expires_at,
                    ),
                )
            conn.commit()
        return True
    except Exception:
        LOGGER.exception("weather_cache_write_failure", extra={"destination_id": destination_id})
        return False


def _find_or_create_destination_insforge(input_name: str, normalized: str, geocode: Callable[[str], dict]) -> tuple[dict, bool]:
    try:
        params = {
            "normalized_name": "eq.{}".format(normalized),
            "order": "updated_at.desc",
            "limit": "1",
        }
        payload = _insforge_request("GET", _records_path("destinations", params))
        records = _records_from_payload(payload)
        if records:
            LOGGER.info("destination_cache_hit", extra={"destination": normalized})
            return _destination_from_row(records[0]), True

        LOGGER.info("destination_cache_miss", extra={"destination": normalized})
        location = geocode(input_name)
        record = {
            "input_name": input_name,
            "normalized_name": normalized,
            "display_name": location.get("name") or input_name,
            "place_type": location.get("category"),
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "country": location.get("country"),
            "region": location.get("admin1"),
            "city": location.get("city"),
            "state": location.get("state"),
            "timezone": location.get("timezone") or "UTC",
            "geocoding_provider": location.get("resolver"),
            "provider_place_id": location.get("provider_place_id"),
        }
        _insforge_request(
            "POST",
            _records_path("destinations"),
            data=json.dumps([record], default=_json_default),
        )
        created_payload = _insforge_request("GET", _records_path("destinations", params))
        created = _records_from_payload(created_payload)
        return _destination_from_row(created[0]) if created else location, False
    except Exception:
        LOGGER.exception("destination_cache_failure", extra={"destination": normalized})
        return geocode(input_name), False


def _get_cached_weather_insforge(destination_id: str, provider: str, forecast_start: datetime.datetime) -> Optional[dict]:
    try:
        params = {
            "destination_id": "eq.{}".format(destination_id),
            "provider": "eq.{}".format(provider),
            "forecast_start": "eq.{}".format(forecast_start.isoformat()),
            "expires_at": "gt.{}".format(datetime.datetime.now().isoformat()),
            "order": "updated_at.desc",
            "limit": "1",
        }
        payload = _insforge_request("GET", _records_path("weather_cache", params))
        records = _records_from_payload(payload)
        if not records:
            return None
        row = records[0]
        weather = _restore_weather(row.get("normalized_weather_json") or row["raw_weather_json"])
        weather.setdefault("sources", {})
        weather["sources"]["cached"] = True
        weather["sources"]["cache_updated_at"] = row["updated_at"]
        return weather
    except Exception:
        LOGGER.exception("weather_cache_read_failure", extra={"destination_id": destination_id})
        return None


def _store_weather_cache_insforge(
    destination_id: str,
    provider: str,
    forecast_start: datetime.datetime,
    forecast_end: datetime.datetime,
    weather: dict,
) -> bool:
    hours_until = (forecast_start - datetime.datetime.now()).total_seconds() / 3600
    ttl = get_forecast_cache_ttl_minutes(hours_until)
    expires_at = datetime.datetime.now() + datetime.timedelta(minutes=ttl)
    record = {
        "destination_id": destination_id,
        "provider": provider,
        "forecast_start": forecast_start.isoformat(),
        "forecast_end": forecast_end.isoformat(),
        "raw_weather_json": weather,
        "normalized_weather_json": weather,
        "expires_at": expires_at.isoformat(),
    }
    try:
        _insforge_request(
            "POST",
            _records_path("weather_cache"),
            data=json.dumps([record], default=_json_default),
        )
        return True
    except Exception:
        LOGGER.exception("weather_cache_write_failure", extra={"destination_id": destination_id})
        return False


def timed_event(event_name: str, **fields: object) -> Callable[[], None]:
    started = time.perf_counter()

    def finish(**more_fields: object) -> None:
        duration_ms = round((time.perf_counter() - started) * 1000)
        payload = {**fields, **more_fields, "durationMs": duration_ms}
        LOGGER.info(event_name, extra=payload)

    return finish
