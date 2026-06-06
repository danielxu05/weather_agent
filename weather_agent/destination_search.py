from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .cache import list_destination_records, normalize_destination_name
from .locations import list_known_locations


INDEX_TTL_SECONDS = int(os.getenv("DESTINATION_INDEX_TTL_SECONDS", str(24 * 60 * 60)))
MAX_PREFIX_LENGTH = 48
STATIC_INDEX_DEFAULT_PATH = Path(__file__).resolve().parents[1] / ".generated" / "destination_index.json"

LOGGER = logging.getLogger(__name__)
_TOKEN_RE = re.compile(r"[^\w]+", re.UNICODE)
_INDEX_CACHE: tuple[float, "DestinationSuggestionIndex"] | None = None
CN_REGION_ALIASES = {
    "anhui": ["安徽", "安徽省"],
    "beijing": ["北京", "北京市"],
    "chongqing": ["重庆", "重庆市"],
    "fujian": ["福建", "福建省"],
    "gansu": ["甘肃", "甘肃省"],
    "guangdong": ["广东", "广东省"],
    "guangxi": ["广西", "广西壮族自治区"],
    "guizhou": ["贵州", "贵州省"],
    "hainan": ["海南", "海南省"],
    "hebei": ["河北", "河北省"],
    "heilongjiang": ["黑龙江", "黑龙江省"],
    "henan": ["河南", "河南省"],
    "hubei": ["湖北", "湖北省"],
    "hunan": ["湖南", "湖南省"],
    "inner mongolia": ["内蒙古", "内蒙古自治区"],
    "jiangsu": ["江苏", "江苏省"],
    "jiangxi": ["江西", "江西省"],
    "jilin": ["吉林", "吉林省"],
    "liaoning": ["辽宁", "辽宁省"],
    "ningxia": ["宁夏", "宁夏回族自治区"],
    "qinghai": ["青海", "青海省"],
    "shaanxi": ["陕西", "陕西省"],
    "shandong": ["山东", "山东省"],
    "shanghai": ["上海", "上海市"],
    "shanxi": ["山西", "山西省"],
    "sichuan": ["四川", "四川省"],
    "tianjin": ["天津", "天津市"],
    "tibet": ["西藏", "西藏自治区"],
    "xinjiang": ["新疆", "新疆维吾尔自治区"],
    "yunnan": ["云南", "云南省"],
    "zhejiang": ["浙江", "浙江省"],
}
CN_CITY_ALIASES = {
    "beijing": ["北京", "北京市"],
    "shanghai": ["上海", "上海市"],
    "shenzhen": ["深圳", "深圳市"],
    "guangzhou": ["广州", "广州市"],
    "hangzhou": ["杭州", "杭州市"],
    "chengdu": ["成都", "成都市"],
    "chongqing": ["重庆", "重庆市"],
    "wuhan": ["武汉", "武汉市"],
    "nanjing": ["南京", "南京市"],
    "suzhou": ["苏州", "苏州市"],
    "xian": ["西安", "西安市"],
    "xi an": ["西安", "西安市"],
    "tianjin": ["天津", "天津市"],
    "qingdao": ["青岛", "青岛市"],
    "dalian": ["大连", "大连市"],
    "xiamen": ["厦门", "厦门市"],
    "shenyang": ["沈阳", "沈阳市"],
    "harbin": ["哈尔滨", "哈尔滨市"],
    "changsha": ["长沙", "长沙市"],
    "zhengzhou": ["郑州", "郑州市"],
    "kunming": ["昆明", "昆明市"],
    "fuzhou": ["福州", "福州市"],
    "jinan": ["济南", "济南市"],
    "ningbo": ["宁波", "宁波市"],
    "wuxi": ["无锡", "无锡市"],
}
CN_COUNTRY_ALIASES = {"cn": ["中国"], "china": ["中国"]}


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

    @classmethod
    def from_payload(cls, payload: dict) -> "DestinationSuggestionIndex":
        records = list(payload.get("records") or [])
        prefix_to_ids = {
            str(prefix): [str(record_id) for record_id in record_ids]
            for prefix, record_ids in dict(payload.get("prefix_to_ids") or {}).items()
        }
        by_id = {str(record.get("id")): record for record in records if record.get("id")}
        return cls(records=records, prefix_to_ids=prefix_to_ids, by_id=by_id)

    def to_payload(self) -> dict:
        return {
            "version": 1,
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "record_count": len(self.records),
            "records": self.records,
            "prefix_to_ids": self.prefix_to_ids,
        }

    def suggest(self, query: str, limit: int = 8, activity: str | None = None) -> list[dict]:
        normalized = normalize_destination_name(query)
        if not normalized:
            return []
        ids = self.prefix_to_ids.get(_tokenize(normalized), [])
        if not ids:
            ids = [record["id"] for record in self.records if normalized in record["normalized"]]
        records = [self.by_id[record_id] for record_id in ids]
        if activity:
            activity_key = str(activity).strip().lower()
            records = sorted(records, key=lambda record: _activity_rank(record, activity_key))
        suggestions = []
        seen = set()
        for record in records:
            suggestion = format_suggestion(record)
            key = (
                normalize_destination_name(suggestion.get("destination") or ""),
                normalize_destination_name(suggestion.get("city") or ""),
                normalize_destination_name(suggestion.get("state") or ""),
                suggestion.get("place_type") or "",
            )
            if key in seen:
                continue
            seen.add(key)
            suggestions.append(suggestion)
            if len(suggestions) >= limit:
                break
        return suggestions


def suggest_destinations(query: str, limit: int = 8, activity: str | None = None) -> list[dict]:
    return _get_index().suggest(query, max(1, min(int(limit or 8), 20)), activity=activity)


def refresh_destination_index(rebuild: bool = False) -> None:
    global _INDEX_CACHE
    _INDEX_CACHE = None
    if rebuild:
        _get_index()


def warm_destination_index() -> None:
    _get_index()


def build_static_destination_index(output_path: str | Path | None = None, limit: int = 3000, require_records: bool = False) -> Path:
    records = list_destination_records(limit=limit)
    if not records:
        if require_records:
            raise RuntimeError("No destination records found. Configure InsForge/database env before building the static destination index.")
        records = _known_location_records()

    index = DestinationSuggestionIndex.build(records)
    destination = Path(output_path) if output_path else _static_index_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(index.to_payload(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return destination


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


def _activity_rank(record: dict, activity: str) -> tuple[int, str]:
    place_type = str(record.get("place_type") or record.get("category") or "general").lower()
    if place_type == activity:
        bucket = 0
    elif place_type == "general":
        bucket = 1
    else:
        bucket = 2
    name = normalize_destination_name(record.get("display_name") or record.get("input_name") or record.get("name") or "")
    return bucket, name


def _get_index() -> DestinationSuggestionIndex:
    global _INDEX_CACHE
    now = time.monotonic()
    if INDEX_TTL_SECONDS > 0 and _INDEX_CACHE and now - _INDEX_CACHE[0] < INDEX_TTL_SECONDS:
        return _INDEX_CACHE[1]

    index = _load_static_index()
    if index is None:
        records = list_destination_records(limit=3000)
        if not records:
            records = _known_location_records()
        index = DestinationSuggestionIndex.build(records)
    if INDEX_TTL_SECONDS > 0:
        _INDEX_CACHE = (now, index)
    return index


def _static_index_path() -> Path:
    configured = os.getenv("DESTINATION_STATIC_INDEX_PATH")
    return Path(configured) if configured else STATIC_INDEX_DEFAULT_PATH


def _load_static_index() -> DestinationSuggestionIndex | None:
    path = _static_index_path()
    if not path.exists():
        return None
    try:
        return DestinationSuggestionIndex.from_payload(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        LOGGER.exception("destination_static_index_load_failure", extra={"path": str(path)})
        return None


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
    names.extend(_localized_aliases(record))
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
    raw_keys.extend(_localized_aliases(record))
    keys = {_tokenize(key) for key in raw_keys if key}
    for key in list(keys):
        tokens = [token for token in key.split() if token]
        keys.update(tokens)
        keys.update(" ".join(tokens[index:]) for index in range(len(tokens)))
    return {key for key in keys if key}


def _localized_aliases(record: dict) -> list[str]:
    aliases: list[str] = []
    city, state = _city_state(record)
    for value, alias_map in [
        (city, CN_CITY_ALIASES),
        (state, CN_REGION_ALIASES),
        (record.get("region") or record.get("admin1"), CN_REGION_ALIASES),
        (record.get("country"), CN_COUNTRY_ALIASES),
    ]:
        key = _tokenize(str(value or ""))
        aliases.extend(alias_map.get(key, []))
    return aliases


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
    normalized = _TOKEN_RE.sub(" ", normalize_destination_name(str(value))).strip()
    return " ".join(token for token in normalized.split() if token != "and")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Destination suggestion index utilities.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    build_command = subcommands.add_parser("build-static-index", help="Build a deploy-time destination prefix index.")
    build_command.add_argument("--output", default=None, help="Output JSON path. Defaults to .generated/destination_index.json.")
    build_command.add_argument("--limit", type=int, default=3000, help="Maximum destination records to include.")
    build_command.add_argument("--require-records", action="store_true", help="Fail instead of falling back to curated local locations.")

    args = parser.parse_args(argv)
    if args.command == "build-static-index":
        try:
            path = build_static_destination_index(args.output, limit=args.limit, require_records=args.require_records)
        except Exception as exc:
            print("Static destination index build failed: {}".format(exc), file=sys.stderr)
            return 1
        print("Wrote static destination index to {}".format(path))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
