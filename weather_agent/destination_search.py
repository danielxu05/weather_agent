from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Iterable

from .cache import list_destination_records, normalize_destination_name
from .locations import list_known_locations


INDEX_TTL_SECONDS = int(os.getenv("DESTINATION_INDEX_TTL_SECONDS", str(24 * 60 * 60)))
MAX_PREFIX_LENGTH = 48

_TOKEN_RE = re.compile(r"[^\w]+", re.UNICODE)
_INDEX_CACHE: tuple[float, "DestinationSuggestionIndex"] | None = None


@dataclass
class DestinationSuggestionIndex:
    records: list[dict]
    prefix_to_ids: dict[str, list[str]]
    by_id: dict[str, dict]

    @classmethod
    def build(cls, records: Iterable[dict]) -> "DestinationSuggestionIndex":
        deduped: dict[str, dict] = {}
        prefix_to_ids: dict[str, list[str]] = {}
        for index, record in enumerate(records):
            record_id = str(record.get("id") or "local-{}".format(index))
            if record_id in deduped:
                continue
            normalized = _normalize_record(record)
            if not normalized:
                continue
            item = {**record, "id": record_id, "normalized": normalized}
            deduped[record_id] = item
            for key in _index_keys(item):
                for prefix in _prefixes(key):
                    bucket = prefix_to_ids.setdefault(prefix, [])
                    if record_id not in bucket:
                        bucket.append(record_id)
        return cls(records=list(deduped.values()), prefix_to_ids=prefix_to_ids, by_id=deduped)

    def suggest(self, query: str, limit: int = 8) -> list[dict]:
        normalized = normalize_destination_name(query)
        if not normalized:
            return [format_suggestion(record) for record in self.records[:limit]]
        ids = self.prefix_to_ids.get(_tokenize(normalized), [])
        if not ids:
            ids = [record["id"] for record in self.records if normalized in record["normalized"]]
        return [format_suggestion(self.by_id[record_id]) for record_id in ids[:limit]]


def suggest_destinations(query: str, limit: int = 8) -> list[dict]:
    return _get_index().suggest(query, max(1, min(int(limit or 8), 20)))


def refresh_destination_index(rebuild: bool = False) -> None:
    global _INDEX_CACHE
    _INDEX_CACHE = None
    if rebuild:
        _get_index()


def warm_destination_index() -> None:
    _get_index()


def format_suggestion(record: dict) -> dict:
    city, state = _city_state(record)
    display_name = record.get("display_name") or record.get("input_name") or record.get("name") or ""
    place_parts = [part for part in [city, state] if part]
    label = "{} - {}".format(display_name, ", ".join(place_parts)) if place_parts else display_name
    return {
        "id": str(record.get("id") or ""),
        "destination": display_name,
        "city": city,
        "state": state,
        "label": label,
        "place_type": record.get("place_type") or record.get("category") or "general",
        "latitude": record.get("latitude"),
        "longitude": record.get("longitude"),
    }


def _get_index() -> DestinationSuggestionIndex:
    global _INDEX_CACHE
    now = time.monotonic()
    if INDEX_TTL_SECONDS > 0 and _INDEX_CACHE and now - _INDEX_CACHE[0] < INDEX_TTL_SECONDS:
        return _INDEX_CACHE[1]

    records = list_destination_records(limit=3000)
    if not records:
        records = _known_location_records()
    index = DestinationSuggestionIndex.build(records)
    if INDEX_TTL_SECONDS > 0:
        _INDEX_CACHE = (now, index)
    return index


def _known_location_records() -> list[dict]:
    records = []
    for location in list_known_locations():
        records.append(
            {
                "id": "known-{}".format(_tokenize(location.get("name", ""))),
                "input_name": location.get("name"),
                "display_name": location.get("name"),
                "place_type": location.get("category"),
                "latitude": location.get("latitude"),
                "longitude": location.get("longitude"),
                "country": location.get("country"),
                "region": location.get("admin1"),
                "city": location.get("city"),
                "state": location.get("state") or location.get("admin1"),
            }
        )
    return records


def _normalize_record(record: dict) -> str:
    names = [
        record.get("display_name"),
        record.get("input_name"),
        record.get("name"),
        record.get("normalized_name"),
        record.get("city"),
        record.get("state"),
        record.get("region"),
    ]
    return _tokenize(" ".join(str(name) for name in names if name))


def _index_keys(record: dict) -> set[str]:
    city, state = _city_state(record)
    display_name = record.get("display_name") or record.get("input_name") or record.get("name")
    raw_keys = [
        display_name,
        record.get("input_name"),
        record.get("normalized_name"),
        city,
        state,
        record.get("region"),
        "{} {}".format(display_name or "", city or ""),
        "{} {} {}".format(display_name or "", city or "", state or ""),
    ]
    keys = {_tokenize(key) for key in raw_keys if key}
    for key in list(keys):
        tokens = [token for token in key.split() if token]
        keys.update(tokens)
        keys.update(" ".join(tokens[index:]) for index in range(len(tokens)))
    return {key for key in keys if key}


def _prefixes(key: str) -> set[str]:
    prefixes = set()
    trimmed = key[:MAX_PREFIX_LENGTH]
    for length in range(1, len(trimmed) + 1):
        prefixes.add(trimmed[:length])
    return prefixes


def _city_state(record: dict) -> tuple[str | None, str | None]:
    city = record.get("city")
    state = record.get("state")
    region = record.get("region") or record.get("admin1")
    if region and (not city or not state):
        if "," in region:
            first, second = [part.strip() for part in region.split(",", 1)]
            city = city or first or None
            state = state or second or None
        elif len(str(region).strip()) <= 3:
            state = state or str(region).strip()
        elif str(region).strip().lower() == "washington":
            state = state or "WA"
        elif str(region).strip().lower() == "california":
            state = state or "CA"
    return city, state


def _tokenize(value: str) -> str:
    return _TOKEN_RE.sub(" ", normalize_destination_name(str(value))).strip()
