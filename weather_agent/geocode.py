from __future__ import annotations

import requests

from .locations import resolve_known_location

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
REQUEST_TIMEOUT_SECONDS = 12


def _search_terms(place: str) -> list:
    raw = (place or "").strip()
    terms = [raw]
    if "," in raw:
        terms.append(raw.split(",", 1)[0].strip())
    return [term for term in terms if term]


def geocode_place(place: str, allow_external: bool = True) -> dict:
    """Resolve a location into latitude/longitude and timezone.

    Curated Seattle-area locations are preferred because they preserve useful
    outdoor context such as terrain and elevation. External geocoding is kept as
    a fallback for development convenience.
    """
    if not place or not place.strip():
        raise ValueError("Place name is required.")

    try:
        return resolve_known_location(place)
    except ValueError:
        if not allow_external:
            raise

    last_error = None
    for term in _search_terms(place):
        for language in ("en", "zh"):
            try:
                response = requests.get(
                    GEOCODING_URL,
                    params={"name": term, "count": 5, "language": language},
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
                response.raise_for_status()
                data = response.json()
            except requests.RequestException as exc:
                last_error = exc
                continue

            results = data.get("results")
            if results:
                best = results[0]
                return {
                    "name": best.get("name"),
                    "category": "general",
                    "country": best.get("country"),
                    "latitude": best.get("latitude"),
                    "longitude": best.get("longitude"),
                    "timezone": best.get("timezone", "UTC"),
                    "admin1": best.get("admin1"),
                    "city": best.get("name"),
                    "state": best.get("admin1"),
                    "elevation_m": best.get("elevation"),
                    "terrain": "general",
                    "resolver": "open_meteo_geocoding",
                }

    if last_error:
        raise ValueError("Could not geocode '{}': {}".format(place, last_error))
    raise ValueError("Could not find any location matching '{}'.".format(place))

