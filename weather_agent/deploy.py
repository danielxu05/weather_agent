from __future__ import annotations

import argparse
import datetime
import logging
import os
import time
from typing import Iterable

import requests

from .cache import cache_enabled, init_cache_schema, normalize_destination_name, upsert_destination_records
from .service import plan_activity


SEED_DESTINATIONS = [
    "Yosemite National Park",
    "Lake Tahoe",
    "Mission Peak",
    "Mount Tamalpais",
    "Point Reyes National Seashore",
    "Half Moon Bay",
    "Big Sur",
    "Joshua Tree National Park",
    "Zion National Park",
    "Grand Canyon National Park",
    "Golden Gate Park",
    "Muir Woods National Monument",
    "Mount Diablo State Park",
    "Santa Cruz",
    "Pinnacles National Park",
]

OVERPASS_URL = os.getenv("OVERPASS_URL", "https://overpass.kumi.systems/api/interpreter")
NOMINATIM_REVERSE_URL = os.getenv("NOMINATIM_REVERSE_URL", "https://nominatim.openstreetmap.org/reverse")
SEATTLE_LATITUDE = 47.6062
SEATTLE_LONGITUDE = -122.3321
DEFAULT_BACKFILL_RADIUS_KM = 80
REVERSE_GEOCODE_PAUSE_SECONDS = 1.0


def configure_logging() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def seed_cache() -> int:
    configure_logging()
    if os.getenv("CACHE_SEED_ENABLED", "true").lower() not in {"1", "true", "yes"}:
        print("Cache seed skipped because CACHE_SEED_ENABLED is false.")
        return 0
    if not cache_enabled():
        print("Cache seed skipped; DATABASE_URL is not configured.")
        return 0

    init_cache_schema()
    start_time = (datetime.datetime.now() + datetime.timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    successes = 0
    failures: list[tuple[str, str]] = []
    for destination in SEED_DESTINATIONS:
        try:
            plan_activity(destination, start_time.isoformat(), "hiking", window_hours=8)
            successes += 1
            print("seeded: {}".format(destination))
        except Exception as exc:
            failures.append((destination, str(exc)))
            print("failed: {} ({})".format(destination, exc))

    print("Seed summary: {} succeeded, {} failed.".format(successes, len(failures)))
    return 1 if failures and successes == 0 else 0


def _overpass_center(element: dict) -> tuple[float | None, float | None]:
    if "lat" in element and "lon" in element:
        return float(element["lat"]), float(element["lon"])
    center = element.get("center") or {}
    if "lat" in center and "lon" in center:
        return float(center["lat"]), float(center["lon"])
    return None, None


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
    state = address.get("state")
    if state == "Washington":
        state = "WA"
    return city, state


def _golf_records_from_overpass(elements: Iterable[dict]) -> list[dict]:
    records = []
    reverse_cache: dict[tuple[float, float], tuple[str | None, str | None]] = {}
    for element in elements:
        tags = element.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        latitude, longitude = _overpass_center(element)
        if latitude is None or longitude is None:
            continue
        city = tags.get("addr:city") or tags.get("is_in:city") or tags.get("addr:county")
        state = tags.get("addr:state") or "WA"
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
        region = state if not city else "{}, {}".format(city, state)
        records.append(
            {
                "input_name": name,
                "normalized_name": normalize_destination_name(name),
                "display_name": name,
                "place_type": "golf",
                "latitude": latitude,
                "longitude": longitude,
                "country": "US",
                "region": region,
                "city": city,
                "state": state,
                "timezone": "America/Los_Angeles",
                "geocoding_provider": "openstreetmap_overpass",
                "provider_place_id": "osm:{}:{}".format(element.get("type"), element.get("id")),
            }
        )
    return records


def backfill_golf_courses(radius_km: int = DEFAULT_BACKFILL_RADIUS_KM, dry_run: bool = False) -> int:
    configure_logging()
    if not cache_enabled():
        print("Backfill skipped; configure INSFORGE_API_URL and INSFORGE_API_KEY first.")
        return 1

    radius_m = max(1, radius_km) * 1000
    query = """
    [out:json][timeout:45];
    (
      node["leisure"="golf_course"](around:{radius},{lat},{lon});
      way["leisure"="golf_course"](around:{radius},{lat},{lon});
      relation["leisure"="golf_course"](around:{radius},{lat},{lon});
    );
    out center tags;
    """.format(radius=radius_m, lat=SEATTLE_LATITUDE, lon=SEATTLE_LONGITUDE)
    response = requests.post(OVERPASS_URL, data=query, headers={"User-Agent": "weather-agent-backfill/0.1"}, timeout=60)
    response.raise_for_status()
    elements = response.json().get("elements", [])
    records = _golf_records_from_overpass(elements)
    print("Found {} named golf course destination(s) within {} km of Seattle.".format(len(records), radius_km))
    if dry_run:
        for record in records[:25]:
            print("- {display_name} ({latitude:.5f}, {longitude:.5f}) [{provider_place_id}]".format(**record))
        if len(records) > 25:
            print("... {} more".format(len(records) - 25))
        return 0

    inserted, updated, skipped = upsert_destination_records(records)
    print("Backfill summary: {} inserted, {} updated, {} skipped.".format(inserted, updated, skipped))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Deployment helpers for Weather Agent.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init-db", help="Create destination and weather cache tables.")
    subcommands.add_parser("seed-cache", help="Seed destination-first weather cache.")
    golf_backfill = subcommands.add_parser("backfill-golf-courses", help="Backfill Seattle-area golf courses into destinations.")
    golf_backfill.add_argument("--radius-km", type=int, default=DEFAULT_BACKFILL_RADIUS_KM)
    golf_backfill.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    configure_logging()
    if args.command == "init-db":
        created = init_cache_schema()
        print("Cache schema ready." if created else "Cache schema skipped; DATABASE_URL is not configured.")
        return 0
    if args.command == "seed-cache":
        return seed_cache()
    if args.command == "backfill-golf-courses":
        return backfill_golf_courses(radius_km=args.radius_km, dry_run=args.dry_run)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
