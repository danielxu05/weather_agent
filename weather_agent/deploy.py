from __future__ import annotations

import argparse
import datetime
import logging
import os
import re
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

HIKING_MOUNTAIN_DESTINATIONS = [
    ("Mount Si", 47.4887, -121.7237, "North Bend", 1270, ["mt si", "mount si trail"]),
    ("Little Si", 47.4864, -121.7552, "North Bend", 478, ["little mount si"]),
    ("Mailbox Peak", 47.4665, -121.6762, "North Bend", 1478, ["mailbox"]),
    ("Mount Teneriffe", 47.4868, -121.6988, "North Bend", 1453, ["teneriffe"]),
    ("Teneriffe Falls", 47.4898, -121.7052, "North Bend", 730, ["kamika falls"]),
    ("Rattlesnake Ledge", 47.4353, -121.7717, "North Bend", 630, ["rattlesnake lake", "rattlesnake"]),
    ("Tiger Mountain", 47.5036, -121.9737, "Issaquah", 914, ["west tiger mountain", "poo poo point"]),
    ("Poo Poo Point", 47.4995, -122.0212, "Issaquah", 563, ["chirico trail"]),
    ("Squak Mountain", 47.5098, -122.0584, "Issaquah", 616, ["squak mountain state park"]),
    ("Cougar Mountain", 47.5318, -122.1121, "Issaquah", 483, ["cougar mountain regional wildland park"]),
    ("Mount Washington", 47.4429, -121.6720, "North Bend", 1351, ["mount washington trail"]),
    ("Dirty Harry's Balcony", 47.4483, -121.6110, "North Bend", 911, ["dirty harry balcony"]),
    ("Granite Mountain", 47.3974, -121.4866, "Snoqualmie Pass", 1719, ["granite mountain lookout"]),
    ("Bandera Mountain", 47.3980, -121.5350, "Snoqualmie Pass", 1579, ["bandera"]),
    ("Mount Defiance", 47.4161, -121.6100, "Snoqualmie Pass", 1706, ["defiance"]),
    ("McClellan Butte", 47.4143, -121.5896, "Snoqualmie Pass", 1572, ["mcclellan butte"]),
    ("Mount Catherine", 47.3695, -121.4234, "Snoqualmie Pass", 1536, ["catherine"]),
    ("Kendall Katwalk", 47.4447, -121.3955, "Snoqualmie Pass", 1646, ["kendall peak", "pacific crest trail kendall"]),
    ("Snow Lake", 47.4569, -121.4120, "Snoqualmie Pass", 1341, ["snow lake trail"]),
    ("Melakwa Lake", 47.4219, -121.4424, "Snoqualmie Pass", 1372, ["melakwa"]),
    ("Pratt Lake", 47.5157, -121.5143, "Snoqualmie Pass", 1039, ["pratt lake trail"]),
    ("Mason Lake", 47.4175, -121.5649, "Snoqualmie Pass", 1280, ["ira spring trail"]),
    ("Mount Pilchuck", 48.0576, -121.7975, "Granite Falls", 1627, ["pilchuck"]),
    ("Lake 22", 48.0771, -121.7452, "Granite Falls", 732, ["lake twenty two", "lake 22 trail"]),
    ("Mount Dickerman", 48.0612, -121.5027, "Darrington", 1746, ["dickerman"]),
    ("Vesper Peak", 48.0201, -121.4875, "Granite Falls", 1894, ["vesper"]),
    ("Mount Forgotten", 48.1758, -121.4374, "Darrington", 1837, ["forgotten meadows"]),
    ("Mount Pugh", 48.1536, -121.3762, "Darrington", 2196, ["pugh"]),
    ("Mount Index", 47.8193, -121.5735, "Index", 1812, ["index"]),
    ("Heybrook Lookout", 47.8080, -121.5356, "Index", 518, ["heybrook"]),
    ("Wallace Falls", 47.8662, -121.6820, "Gold Bar", 503, ["wallace falls state park"]),
    ("Mount Baring", 47.7748, -121.4882, "Skykomish", 1873, ["baring mountain"]),
    ("Mount Persis", 47.7925, -121.5740, "Index", 1664, ["persis"]),
    ("Mount Townsend", 47.8567, -123.0341, "Quilcene", 1914, ["townsend"]),
    ("Mount Ellinor", 47.5229, -123.2457, "Hoodsport", 1816, ["ellinor"]),
    ("Mount Walker", 47.7918, -122.9147, "Quilcene", 853, ["mount walker viewpoint"]),
    ("Mount Storm King", 48.0587, -123.7893, "Port Angeles", 1375, ["storm king"]),
    ("Hurricane Hill", 47.9782, -123.5178, "Port Angeles", 1757, ["hurricane ridge"]),
    ("Mount Rainier National Park", 46.8797, -121.7269, "Ashford", 1647, ["rainier", "mt rainier"]),
    ("Mount Fremont Lookout", 46.9141, -121.6725, "Mount Rainier", 2195, ["fremont lookout"]),
    ("Burroughs Mountain", 46.9162, -121.7047, "Mount Rainier", 2376, ["burroughs"]),
    ("Tolmie Peak", 46.9326, -121.8602, "Mount Rainier", 1804, ["tolmie peak lookout"]),
]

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


def _golf_records_from_overpass(elements: Iterable[dict], default_state: str = DEFAULT_CENTER_STATE) -> list[dict]:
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
        city, state = _city_state_from_tags(tags, latitude, longitude, reverse_cache, default_state=default_state)
        records.append(
            {
                "input_name": name,
                "normalized_name": normalize_destination_name(name),
                "display_name": name,
                "place_type": "golf",
                "latitude": latitude,
                "longitude": longitude,
                "country": "US",
                "region": _region(city, state),
                "city": city,
                "state": state,
                "timezone": "America/Los_Angeles",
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


def _hiking_mountain_records() -> list[dict]:
    records = []
    for name, latitude, longitude, city, _elevation_m, _aliases in HIKING_MOUNTAIN_DESTINATIONS:
        records.append(
            {
                "input_name": name,
                "normalized_name": normalize_destination_name(name),
                "display_name": name,
                "place_type": "hiking",
                "latitude": latitude,
                "longitude": longitude,
                "country": "US",
                "region": "{}, WA".format(city),
                "city": city,
                "state": "WA",
                "timezone": "America/Los_Angeles",
                "geocoding_provider": "curated_hiking_seed",
                "provider_place_id": "curated:hiking:{}".format(normalize_destination_name(name).replace(" ", "-")),
            }
        )
    return records


def backfill_hiking_mountains(dry_run: bool = False) -> int:
    configure_logging()
    if not cache_enabled():
        print("Backfill skipped; configure INSFORGE_API_URL and INSFORGE_API_KEY first.")
        return 1

    records = _hiking_mountain_records()
    print("Prepared {} curated Seattle-area hiking mountain destination(s).".format(len(records)))
    if dry_run:
        for record in records:
            print("- {display_name} ({city}, {state}) {latitude:.5f}, {longitude:.5f}".format(**record))
        return 0

    inserted, updated, skipped = upsert_destination_records(records)
    print("Backfill summary: {} inserted, {} updated, {} skipped.".format(inserted, updated, skipped))
    return 0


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
    default_state: str = DEFAULT_CENTER_STATE,
) -> int:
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
    """.format(radius=radius_m, lat=center_latitude, lon=center_longitude)
    elements = _fetch_overpass(query)
    records = _golf_records_from_overpass(elements, default_state=default_state)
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


def _add_center_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--center-label", default=DEFAULT_CENTER_LABEL)
    parser.add_argument("--center-lat", type=float, default=DEFAULT_CENTER_LATITUDE)
    parser.add_argument("--center-lon", type=float, default=DEFAULT_CENTER_LONGITUDE)
    parser.add_argument("--default-state", default=DEFAULT_CENTER_STATE)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deployment helpers for Weather Agent.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init-db", help="Create destination and weather cache tables.")
    subcommands.add_parser("seed-cache", help="Seed destination-first weather cache.")
    golf_backfill = subcommands.add_parser("backfill-golf-courses", help="Backfill Seattle-area golf courses into destinations.")
    golf_backfill.add_argument("--radius-km", type=int, default=DEFAULT_BACKFILL_RADIUS_KM)
    golf_backfill.add_argument("--dry-run", action="store_true")
    _add_center_arguments(golf_backfill)
    hiking_backfill = subcommands.add_parser("backfill-hiking-mountains", help="Backfill curated Seattle-area hiking mountains into destinations.")
    hiking_backfill.add_argument("--dry-run", action="store_true")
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
        return seed_cache()
    if args.command == "backfill-golf-courses":
        return backfill_golf_courses(
            radius_km=args.radius_km,
            dry_run=args.dry_run,
            center_label=args.center_label,
            center_latitude=args.center_lat,
            center_longitude=args.center_lon,
            default_state=args.default_state,
        )
    if args.command == "backfill-hiking-mountains":
        return backfill_hiking_mountains(dry_run=args.dry_run)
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
