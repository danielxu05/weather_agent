from __future__ import annotations

from typing import Dict, List


KNOWN_LOCATIONS: Dict[str, dict] = {
    "mount si": {
        "name": "Mount Si",
        "category": "hiking",
        "latitude": 47.4887,
        "longitude": -121.7237,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 1270,
        "terrain": "mountain",
        "aliases": ["mt si", "mount si trail"],
    },
    "mailbox peak": {
        "name": "Mailbox Peak",
        "category": "hiking",
        "latitude": 47.4665,
        "longitude": -121.6762,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 1478,
        "terrain": "mountain",
        "aliases": ["mailbox"],
    },
    "rattlesnake ledge": {
        "name": "Rattlesnake Ledge",
        "category": "hiking",
        "latitude": 47.4353,
        "longitude": -121.7717,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 630,
        "terrain": "mountain",
        "aliases": ["rattlesnake lake", "rattlesnake"],
    },
    "tiger mountain": {
        "name": "Tiger Mountain",
        "category": "hiking",
        "latitude": 47.5036,
        "longitude": -121.9737,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 914,
        "terrain": "mountain",
        "aliases": ["west tiger mountain", "poo poo point"],
    },
    "mount rainier": {
        "name": "Mount Rainier National Park",
        "category": "hiking",
        "latitude": 46.8797,
        "longitude": -121.7269,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 1647,
        "terrain": "mountain",
        "aliases": ["rainier", "mount rainier national park", "mt rainier"],
    },
    "chambers bay": {
        "name": "Chambers Bay",
        "category": "golf",
        "latitude": 47.2001,
        "longitude": -122.5703,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 60,
        "terrain": "coastal",
        "aliases": ["chambers bay golf", "chambers bay golf course"],
    },
    "the golf club at newcastle": {
        "name": "The Golf Club at Newcastle",
        "category": "golf",
        "latitude": 47.5339,
        "longitude": -122.1512,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 300,
        "terrain": "ridge",
        "aliases": ["newcastle golf", "golf club at newcastle", "newcastle"],
    },
    "jefferson park golf course": {
        "name": "Jefferson Park Golf Course",
        "category": "golf",
        "latitude": 47.5688,
        "longitude": -122.3094,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 110,
        "terrain": "urban",
        "aliases": ["jefferson park", "jefferson golf"],
    },
    "west seattle golf course": {
        "name": "West Seattle Golf Course",
        "category": "golf",
        "latitude": 47.5598,
        "longitude": -122.3748,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 80,
        "terrain": "urban",
        "aliases": ["west seattle golf"],
    },
    "washington national golf club": {
        "name": "Washington National Golf Club",
        "category": "golf",
        "latitude": 47.3107,
        "longitude": -122.0915,
        "timezone": "America/Los_Angeles",
        "admin1": "Washington",
        "country": "United States",
        "elevation_m": 150,
        "terrain": "foothill",
        "aliases": ["washington national", "uw golf course"],
    },
}


def _normalize(value: str) -> str:
    return " ".join((value or "").strip().lower().replace(",", " ").split())


def list_known_locations() -> List[dict]:
    return [dict(value) for value in KNOWN_LOCATIONS.values()]


def resolve_known_location(query: str) -> dict:
    normalized = _normalize(query)
    if not normalized:
        raise ValueError("Location is required.")

    for key, location in KNOWN_LOCATIONS.items():
        names = [key, location["name"]] + location.get("aliases", [])
        if any(_normalize(name) == normalized for name in names):
            resolved = dict(location)
            resolved["resolver"] = "known_locations"
            return resolved

    for key, location in KNOWN_LOCATIONS.items():
        names = [key, location["name"]] + location.get("aliases", [])
        if any(_normalize(name) in normalized or normalized in _normalize(name) for name in names):
            resolved = dict(location)
            resolved["resolver"] = "known_locations"
            return resolved

    raise ValueError("Unknown curated location '{}'. Try one of: {}.".format(query, ", ".join(sorted(loc["name"] for loc in KNOWN_LOCATIONS.values()))))

