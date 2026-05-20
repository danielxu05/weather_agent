from __future__ import annotations

import argparse
import datetime
import logging
import os

from .cache import cache_enabled, init_cache_schema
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Deployment helpers for Weather Agent.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init-db", help="Create destination and weather cache tables.")
    subcommands.add_parser("seed-cache", help="Seed destination-first weather cache.")
    args = parser.parse_args()

    configure_logging()
    if args.command == "init-db":
        created = init_cache_schema()
        print("Cache schema ready." if created else "Cache schema skipped; DATABASE_URL is not configured.")
        return 0
    if args.command == "seed-cache":
        return seed_cache()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
