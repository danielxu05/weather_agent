from __future__ import annotations

import argparse
import datetime
import logging
import os
import re
import time
from typing import Iterable

import requests

from .activity import ACTIVITY_PROFILES
from .cache import cache_enabled, init_cache_schema, list_destination_records, normalize_destination_name, upsert_destination_records
from .service import warm_weather_cache


OVERPASS_URL = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
OVERPASS_FALLBACK_URLS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]
NOMINATIM_REVERSE_URL = os.getenv("NOMINATIM_REVERSE_URL", "https://nominatim.openstreetmap.org/reverse")
DEFAULT_CENTER_LABEL = "Seattle"
DEFAULT_CENTER_LATITUDE = 47.6062
DEFAULT_CENTER_LONGITUDE = -122.3321
DEFAULT_CENTER_STATE = "WA"
DEFAULT_BACKFILL_RADIUS_KM = 80
DEFAULT_HIKING_RADIUS_KM = 120
DEFAULT_HIKING_MAX_RECORDS = 150
DEFAULT_TENNIS_RADIUS_KM = 50
DEFAULT_CACHE_SEED_LIMIT = 24
REVERSE_GEOCODE_PAUSE_SECONDS = 1.0
STATE_ABBREVIATIONS = {
    "Washington": "WA",
    "California": "CA",
    "Oregon": "OR",
    "Nevada": "NV",
    "Idaho": "ID",
}
GENERIC_HIKING_NAMES = {
    "bench",
    "bridge",
    "camp",
    "campground",
    "creek",
    "lake",
    "lookout",
    "overlook",
    "parking",
    "picnic area",
    "ridge",
    "shelter",
    "summit",
    "trail",
    "trailhead",
    "view",
    "viewpoint",
}
GENERIC_TENNIS_NAMES = {
    "court",
    "courts",
    "tennis",
    "tennis court",
    "tennis courts",
}


def _clean_golf_name(name: str) -> str:
    cleaned = _clean_hiking_name(name)
    return re.sub(r"\bpitch\s+and\s+putt\b", "Pitch & Putt", cleaned, flags=re.IGNORECASE)


def configure_logging() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _seedable_destination_records(limit: int, activity_filter: str | None = None) -> list[tuple[str, str]]:
    records = list_destination_records(limit=min(max(limit * 5, limit), 5000))
    destinations: list[tuple[str, str]] = []
    seen = set()
    for record in records:
        activity = record.get("place_type") or record.get("category")
        if activity not in ACTIVITY_PROFILES:
            continue
        if activity_filter and activity != activity_filter:
            continue
        destination = (record.get("display_name") or record.get("input_name") or "").strip()
        if not destination:
            continue
        key = (destination.lower(), activity)
        if key in seen:
            continue
        seen.add(key)
        destinations.append((destination, activity))
        if len(destinations) >= limit:
            break
    return destinations


def seed_cache(limit: int = DEFAULT_CACHE_SEED_LIMIT, activity_filter: str | None = None) -> int:
    configure_logging()
    if os.getenv("CACHE_SEED_ENABLED", "true").lower() not in {"1", "true", "yes"}:
        print("Cache seed skipped because CACHE_SEED_ENABLED is false.")
        return 0
    if not cache_enabled():
        print("Cache seed skipped; DATABASE_URL is not configured.")
        return 0

    init_cache_schema()
    safe_limit = max(1, min(limit, 250))
    seed_targets = _seedable_destination_records(safe_limit, activity_filter=activity_filter)
    if not seed_targets:
        print("Cache seed skipped; no seedable destinations found in destination DB. Run a backfill command first.")
        return 0

    start_time = (datetime.datetime.now() + datetime.timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    successes = 0
    failures: list[tuple[str, str]] = []
    for destination, activity in seed_targets:
        try:
            warm_weather_cache(destination, start_time.isoformat())
            successes += 1
            print("seeded: {} ({})".format(destination, activity))
        except Exception as exc:
            failures.append((destination, str(exc)))
            print("failed: {} / {} ({})".format(destination, activity, exc))

    print("Seed summary: {} succeeded, {} failed.".format(successes, len(failures)))
    return 1 if failures and successes == 0 else 0


def _overpass_center(element: dict) -> tuple[float | None, float | None]:
    if "lat" in element and "lon" in element:
        return float(element["lat"]), float(element["lon"])
    center = element.get("center") or {}
    if "lat" in center and "lon" in center:
        return float(center["lat"]), float(center["lon"])
    return None, None


def _fetch_overpass(query: str) -> list[dict]:
    errors = []
    endpoints = [OVERPASS_URL] + [url for url in OVERPASS_FALLBACK_URLS if url != OVERPASS_URL]
    for endpoint in endpoints:
        try:
            response = requests.post(endpoint, data=query, headers={"User-Agent": "weather-agent-backfill/0.1"}, timeout=90)
            response.raise_for_status()
            return response.json().get("elements", [])
        except requests.RequestException as exc:
            errors.append("{} ({})".format(endpoint, exc))
    raise RuntimeError("All Overpass endpoints failed: {}".format("; ".join(errors)))


def _reverse_city_state(latitude: float, longitude: float) -> tuple[str | None, str | None]:
    params = {
        "format": "jsonv2",
        "lat": latitude,
        "lon": longitude,
        "zoom": 10,
        "addressdetails": 1,
    }
    response = requests.get(
        NOMINATIM_REVERSE_URL,
        params=params,
        headers={"User-Agent": "weather-agent-backfill/0.1"},
        timeout=20,
    )
    response.raise_for_status()
    address = response.json().get("address") or {}
    city = (
        address.get("city")
        or address.get("town")
        or address.get("village")
        or address.get("suburb")
        or address.get("county")
    )
    state = _normalize_state(address.get("state"))
    return city, state


def _normalize_state(state: str | None) -> str | None:
    if not state:
        return None
    return STATE_ABBREVIATIONS.get(state, state)


def _city_state_from_tags(
    tags: dict,
    latitude: float,
    longitude: float,
    reverse_cache: dict[tuple[float, float], tuple[str | None, str | None]],
    default_state: str = DEFAULT_CENTER_STATE,
) -> tuple[str | None, str]:
    city = tags.get("addr:city") or tags.get("is_in:city") or tags.get("addr:county")
    state = _normalize_state(tags.get("addr:state")) or default_state
    if not city:
        cache_key = (round(latitude, 3), round(longitude, 3))
        if cache_key not in reverse_cache:
            try:
                reverse_cache[cache_key] = _reverse_city_state(latitude, longitude)
                time.sleep(REVERSE_GEOCODE_PAUSE_SECONDS)
            except Exception:
                reverse_cache[cache_key] = (None, state)
        reverse_city, reverse_state = reverse_cache[cache_key]
        city = reverse_city or city
        state = reverse_state or state
    return city, state


def _region(city: str | None, state: str) -> str:
    return state if not city else "{}, {}".format(city, state)


def _display_region(city: str | None, state: str | None, country: str) -> str:
    if city and state:
        return "{}, {}".format(city, state)
    if city:
        return "{}, {}".format(city, country)
    return state or country


def _clean_hiking_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip())


def _is_quality_hiking_name(name: str) -> bool:
    normalized = normalize_destination_name(name)
    if not normalized or len(normalized) < 3:
        return False
    if normalized in GENERIC_HIKING_NAMES:
        return False
    if normalized.isdigit():
        return False
    return True


def _is_quality_tennis_name(name: str) -> bool:
    normalized = normalize_destination_name(name)
    if not normalized or len(normalized) < 3:
        return False
    if normalized in GENERIC_TENNIS_NAMES:
        return False
    if re.fullmatch(r"tennis courts?(?: \d+| [a-z])?", normalized):
        return False
    return True


def _golf_records_from_overpass(
    elements: Iterable[dict],
    default_state: str | None = DEFAULT_CENTER_STATE,
    country: str = "US",
    timezone: str = "America/Los_Angeles",
) -> list[dict]:
    records = []
    reverse_cache: dict[tuple[float, float], tuple[str | None, str | None]] = {}
    for element in elements:
        tags = element.get("tags") or {}
        name = _clean_golf_name(tags.get("name") or "")
        if not name:
            continue
        latitude, longitude = _overpass_center(element)
        if latitude is None or longitude is None:
            continue
        city, state = _city_state_from_tags(tags, latitude, longitude, reverse_cache, default_state=default_state)
        state = state or default_state
        records.append(
            {
                "input_name": name,
                "normalized_name": normalize_destination_name(name),
                "display_name": name,
                "place_type": "golf",
                "latitude": latitude,
                "longitude": longitude,
                "country": country,
                "region": _display_region(city, state, country),
                "city": city,
                "state": state,
                "timezone": timezone,
                "geocoding_provider": "openstreetmap_overpass",
                "provider_place_id": "osm:{}:{}".format(element.get("type"), element.get("id")),
            }
        )
    return records


def _tennis_records_from_overpass(
    elements: Iterable[dict],
    default_state: str | None = DEFAULT_CENTER_STATE,
    country: str = "US",
    timezone: str = "America/Los_Angeles",
) -> list[dict]:
    records = []
    seen = set()
    reverse_cache: dict[tuple[float, float], tuple[str | None, str | None]] = {}
    for element in elements:
        tags = element.get("tags") or {}
        name = _clean_hiking_name(tags.get("name") or tags.get("operator") or tags.get("brand") or "")
        normalized = normalize_destination_name(name)
        if not _is_quality_tennis_name(name):
            continue
        latitude, longitude = _overpass_center(element)
        if latitude is None or longitude is None:
            continue
        coordinate_key = (round(latitude, 4), round(longitude, 4))
        key = (normalized, coordinate_key)
        if key in seen:
            continue
        seen.add(key)
        city, state = _city_state_from_tags(tags, latitude, longitude, reverse_cache, default_state=default_state)
        state = state or default_state
        records.append(
            {
                "input_name": name,
                "normalized_name": normalized,
                "display_name": name,
                "place_type": "tennis",
                "latitude": latitude,
                "longitude": longitude,
                "country": country,
                "region": _display_region(city, state, country),
                "city": city,
                "state": state,
                "timezone": timezone,
                "geocoding_provider": "openstreetmap_overpass",
                "provider_place_id": "osm:{}:{}".format(element.get("type"), element.get("id")),
            }
        )
    return records


def _hiking_records_from_overpass(elements: Iterable[dict], max_records: int = DEFAULT_HIKING_MAX_RECORDS, default_state: str = DEFAULT_CENTER_STATE) -> list[dict]:
    records = []
    seen = set()
    reverse_cache: dict[tuple[float, float], tuple[str | None, str | None]] = {}
    for element in elements:
        tags = element.get("tags") or {}
        raw_name = tags.get("name") or tags.get("ref")
        name = _clean_hiking_name(raw_name or "")
        if not _is_quality_hiking_name(name):
            continue
        latitude, longitude = _overpass_center(element)
        if latitude is None or longitude is None:
            continue
        normalized = normalize_destination_name(name)
        coordinate_key = (round(latitude, 4), round(longitude, 4))
        key = (normalized, coordinate_key)
        if key in seen:
            continue
        seen.add(key)
        city, state = _city_state_from_tags(tags, latitude, longitude, reverse_cache, default_state=default_state)
        osm_type = element.get("type")
        osm_id = element.get("id")
        records.append(
            {
                "input_name": name,
                "normalized_name": normalized,
                "display_name": name,
                "place_type": "hiking",
                "latitude": latitude,
                "longitude": longitude,
                "country": "US",
                "region": _region(city, state),
                "city": city,
                "state": state,
                "timezone": "America/Los_Angeles",
                "geocoding_provider": "openstreetmap_overpass",
                "provider_place_id": "osm:{}:{}".format(osm_type, osm_id),
            }
        )
        if len(records) >= max_records:
            break
    return records


def discover_hiking_destinations(
    radius_km: int = DEFAULT_HIKING_RADIUS_KM,
    max_records: int = DEFAULT_HIKING_MAX_RECORDS,
    center_latitude: float = DEFAULT_CENTER_LATITUDE,
    center_longitude: float = DEFAULT_CENTER_LONGITUDE,
    default_state: str = DEFAULT_CENTER_STATE,
) -> list[dict]:
    radius_m = max(1, radius_km) * 1000
    query = """
    [out:json][timeout:60];
    (
      node["natural"="peak"]["name"](around:{radius},{lat},{lon});
      way["natural"="peak"]["name"](around:{radius},{lat},{lon});
      relation["natural"="peak"]["name"](around:{radius},{lat},{lon});
      node["tourism"="viewpoint"]["name"](around:{radius},{lat},{lon});
      way["tourism"="viewpoint"]["name"](around:{radius},{lat},{lon});
      relation["tourism"="viewpoint"]["name"](around:{radius},{lat},{lon});
      relation["route"="hiking"]["name"](around:{radius},{lat},{lon});
    );
    out center tags;
    """.format(radius=radius_m, lat=center_latitude, lon=center_longitude)
    elements = _fetch_overpass(query)
    return _hiking_records_from_overpass(elements, max_records=max_records, default_state=default_state)


def backfill_hiking_destinations(
    radius_km: int = DEFAULT_HIKING_RADIUS_KM,
    max_records: int = DEFAULT_HIKING_MAX_RECORDS,
    dry_run: bool = False,
    center_label: str = DEFAULT_CENTER_LABEL,
    center_latitude: float = DEFAULT_CENTER_LATITUDE,
    center_longitude: float = DEFAULT_CENTER_LONGITUDE,
    default_state: str = DEFAULT_CENTER_STATE,
) -> int:
    configure_logging()
    if not cache_enabled():
        print("Backfill skipped; configure INSFORGE_API_URL and INSFORGE_API_KEY first.")
        return 1

    records = discover_hiking_destinations(
        radius_km=radius_km,
        max_records=max_records,
        center_latitude=center_latitude,
        center_longitude=center_longitude,
        default_state=default_state,
    )
    print("Discovered {} hiking destination candidate(s) within {} km of {}.".format(len(records), radius_km, center_label))
    if dry_run:
        for record in records:
            print("- {display_name} ({city}, {state}) {latitude:.5f}, {longitude:.5f} [{provider_place_id}]".format(**record))
        return 0

    inserted, updated, skipped = upsert_destination_records(records)
    print("Backfill summary: {} inserted, {} updated, {} skipped.".format(inserted, updated, skipped))
    return 0


def backfill_golf_courses(
    radius_km: int = DEFAULT_BACKFILL_RADIUS_KM,
    dry_run: bool = False,
    center_label: str = DEFAULT_CENTER_LABEL,
    center_latitude: float = DEFAULT_CENTER_LATITUDE,
    center_longitude: float = DEFAULT_CENTER_LONGITUDE,
    default_state: str | None = DEFAULT_CENTER_STATE,
    country: str = "US",
    timezone: str = "America/Los_Angeles",
) -> int:
    configure_logging()
    if not cache_enabled():
        print("Backfill skipped; configure INSFORGE_API_URL and INSFORGE_API_KEY first.")
        return 1

    records = discover_golf_courses(
        radius_km=radius_km,
        center_latitude=center_latitude,
        center_longitude=center_longitude,
        default_state=default_state,
        country=country,
        timezone=timezone,
    )
    print("Found {} named golf course destination(s) within {} km of {}.".format(len(records), radius_km, center_label))
    if dry_run:
        for record in records[:25]:
            print("- {display_name} ({latitude:.5f}, {longitude:.5f}) [{provider_place_id}]".format(**record))
        if len(records) > 25:
            print("... {} more".format(len(records) - 25))
        return 0

    inserted, updated, skipped = upsert_destination_records(records)
    print("Backfill summary: {} inserted, {} updated, {} skipped.".format(inserted, updated, skipped))
    return 0


def discover_golf_courses(
    radius_km: int = DEFAULT_BACKFILL_RADIUS_KM,
    center_latitude: float = DEFAULT_CENTER_LATITUDE,
    center_longitude: float = DEFAULT_CENTER_LONGITUDE,
    default_state: str | None = DEFAULT_CENTER_STATE,
    country: str = "US",
    timezone: str = "America/Los_Angeles",
) -> list[dict]:
    radius_m = max(1, radius_km) * 1000
    query = """
    [out:json][timeout:45];
    (
      node["leisure"="golf_course"](around:{radius},{lat},{lon});
      way["leisure"="golf_course"](around:{radius},{lat},{lon});
      relation["leisure"="golf_course"](around:{radius},{lat},{lon});
      node["leisure"="miniature_golf"](around:{radius},{lat},{lon});
      way["leisure"="miniature_golf"](around:{radius},{lat},{lon});
      relation["leisure"="miniature_golf"](around:{radius},{lat},{lon});
    );
    out center tags;
    """.format(radius=radius_m, lat=center_latitude, lon=center_longitude)
    elements = _fetch_overpass(query)
    return _golf_records_from_overpass(elements, default_state=default_state, country=country, timezone=timezone)


def backfill_tennis_courts(
    radius_km: int = DEFAULT_TENNIS_RADIUS_KM,
    dry_run: bool = False,
    center_label: str = DEFAULT_CENTER_LABEL,
    center_latitude: float = DEFAULT_CENTER_LATITUDE,
    center_longitude: float = DEFAULT_CENTER_LONGITUDE,
    default_state: str | None = DEFAULT_CENTER_STATE,
    country: str = "US",
    timezone: str = "America/Los_Angeles",
) -> int:
    configure_logging()
    if not cache_enabled():
        print("Backfill skipped; configure INSFORGE_API_URL and INSFORGE_API_KEY first.")
        return 1

    records = discover_tennis_courts(
        radius_km=radius_km,
        center_latitude=center_latitude,
        center_longitude=center_longitude,
        default_state=default_state,
        country=country,
        timezone=timezone,
    )
    print("Found {} named tennis court destination(s) within {} km of {}.".format(len(records), radius_km, center_label))
    if dry_run:
        for record in records[:25]:
            print("- {display_name} ({latitude:.5f}, {longitude:.5f}) [{provider_place_id}]".format(**record))
        if len(records) > 25:
            print("... {} more".format(len(records) - 25))
        return 0

    inserted, updated, skipped = upsert_destination_records(records)
    print("Backfill summary: {} inserted, {} updated, {} skipped.".format(inserted, updated, skipped))
    return 0


def discover_tennis_courts(
    radius_km: int = DEFAULT_TENNIS_RADIUS_KM,
    center_latitude: float = DEFAULT_CENTER_LATITUDE,
    center_longitude: float = DEFAULT_CENTER_LONGITUDE,
    default_state: str | None = DEFAULT_CENTER_STATE,
    country: str = "US",
    timezone: str = "America/Los_Angeles",
) -> list[dict]:
    radius_m = max(1, radius_km) * 1000
    query = """
    [out:json][timeout:45];
    (
      node["name"]["sport"="tennis"](around:{radius},{lat},{lon});
      way["name"]["sport"="tennis"](around:{radius},{lat},{lon});
      relation["name"]["sport"="tennis"](around:{radius},{lat},{lon});
    );
    out center tags;
    """.format(radius=radius_m, lat=center_latitude, lon=center_longitude)
    elements = _fetch_overpass(query)
    return _tennis_records_from_overpass(elements, default_state=default_state, country=country, timezone=timezone)


def _add_center_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--center-label", default=DEFAULT_CENTER_LABEL)
    parser.add_argument("--center-lat", type=float, default=DEFAULT_CENTER_LATITUDE)
    parser.add_argument("--center-lon", type=float, default=DEFAULT_CENTER_LONGITUDE)
    parser.add_argument("--default-state", default=DEFAULT_CENTER_STATE)
    parser.add_argument("--country", default="US")
    parser.add_argument("--timezone", default="America/Los_Angeles")


def main() -> int:
    parser = argparse.ArgumentParser(description="Deployment helpers for Weather Agent.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init-db", help="Create destination and weather cache tables.")
    seed_cache_parser = subcommands.add_parser("seed-cache", help="Seed destination-first weather cache from destination DB.")
    seed_cache_parser.add_argument("--limit", type=int, default=DEFAULT_CACHE_SEED_LIMIT)
    seed_cache_parser.add_argument("--activity", choices=sorted(ACTIVITY_PROFILES))
    golf_backfill = subcommands.add_parser("backfill-golf-courses", help="Backfill Seattle-area golf courses into destinations.")
    golf_backfill.add_argument("--radius-km", type=int, default=DEFAULT_BACKFILL_RADIUS_KM)
    golf_backfill.add_argument("--dry-run", action="store_true")
    _add_center_arguments(golf_backfill)
    tennis_backfill = subcommands.add_parser("backfill-tennis-courts", help="Backfill named tennis courts into destinations.")
    tennis_backfill.add_argument("--radius-km", type=int, default=DEFAULT_TENNIS_RADIUS_KM)
    tennis_backfill.add_argument("--dry-run", action="store_true")
    _add_center_arguments(tennis_backfill)
    hiking_discover = subcommands.add_parser("discover-hiking-destinations", help="Discover hiking destinations from OpenStreetMap without writing to the database.")
    hiking_discover.add_argument("--radius-km", type=int, default=DEFAULT_HIKING_RADIUS_KM)
    hiking_discover.add_argument("--max-records", type=int, default=DEFAULT_HIKING_MAX_RECORDS)
    _add_center_arguments(hiking_discover)
    hiking_backfill_osm = subcommands.add_parser("backfill-hiking-destinations", help="Discover and backfill hiking destinations from OpenStreetMap.")
    hiking_backfill_osm.add_argument("--radius-km", type=int, default=DEFAULT_HIKING_RADIUS_KM)
    hiking_backfill_osm.add_argument("--max-records", type=int, default=DEFAULT_HIKING_MAX_RECORDS)
    hiking_backfill_osm.add_argument("--dry-run", action="store_true")
    _add_center_arguments(hiking_backfill_osm)
    args = parser.parse_args()

    configure_logging()
    if args.command == "init-db":
        created = init_cache_schema()
        print("Cache schema ready." if created else "Cache schema skipped; DATABASE_URL is not configured.")
        return 0
    if args.command == "seed-cache":
        return seed_cache(limit=args.limit, activity_filter=args.activity)
    if args.command == "backfill-golf-courses":
        return backfill_golf_courses(
            radius_km=args.radius_km,
            dry_run=args.dry_run,
            center_label=args.center_label,
            center_latitude=args.center_lat,
            center_longitude=args.center_lon,
            default_state=args.default_state,
            country=args.country,
            timezone=args.timezone,
        )
    if args.command == "backfill-tennis-courts":
        return backfill_tennis_courts(
            radius_km=args.radius_km,
            dry_run=args.dry_run,
            center_label=args.center_label,
            center_latitude=args.center_lat,
            center_longitude=args.center_lon,
            default_state=args.default_state,
            country=args.country,
            timezone=args.timezone,
        )
    if args.command == "discover-hiking-destinations":
        records = discover_hiking_destinations(
            radius_km=args.radius_km,
            max_records=args.max_records,
            center_latitude=args.center_lat,
            center_longitude=args.center_lon,
            default_state=args.default_state,
        )
        print("Discovered {} hiking destination candidate(s) within {} km of {}.".format(len(records), args.radius_km, args.center_label))
        for record in records:
            print("- {display_name} ({city}, {state}) {latitude:.5f}, {longitude:.5f} [{provider_place_id}]".format(**record))
        return 0
    if args.command == "backfill-hiking-destinations":
        return backfill_hiking_destinations(
            radius_km=args.radius_km,
            max_records=args.max_records,
            dry_run=args.dry_run,
            center_label=args.center_label,
            center_latitude=args.center_lat,
            center_longitude=args.center_lon,
            default_state=args.default_state,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
