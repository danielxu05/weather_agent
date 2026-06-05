from __future__ import annotations

import argparse
import sys

from .activity import ACTIVITY_PROFILES
from .locations import list_known_locations
from .service import plan_activity


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Decision-focused outdoor weather planner.")
    parser.add_argument("--location", "-l", help="Place name, trail, course, park, or address.")
    parser.add_argument("--datetime", "--time", "-d", dest="date_time", help="Target local date/time, e.g. '2026-05-17 09:00' or 'tomorrow morning'.")
    parser.add_argument("--activity", "-a", choices=sorted(ACTIVITY_PROFILES), help="Activity type: golf, hiking, or tennis.")
    parser.add_argument("--window", "-w", type=int, default=4, help="Search window in hours around the target time.")
    parser.add_argument("--locations", action="store_true", help="List curated MVP locations.")
    return parser.parse_args()


def prompt_for_missing(args: argparse.Namespace) -> argparse.Namespace:
    if not args.location:
        args.location = input("Where are you going? ").strip()
    if not args.activity:
        args.activity = input("What activity? (golf/hiking/tennis) ").strip().lower()
    if not args.date_time:
        args.date_time = input("What time? ").strip()
    return args


def display_locations() -> None:
    print("Curated MVP locations")
    print("---------------------")
    for location in sorted(list_known_locations(), key=lambda item: item["name"]):
        print("- {} ({})".format(location["name"], location["category"]))


def display_result(result: dict) -> None:
    weather = result["weather"]
    print("\nOutdoor Weather Agent")
    print("---------------------")
    print("Location: {name}, {admin1}".format(**result["location"]))
    print("Activity: {}".format(result["activity"]))
    print("Requested time: {}".format(result["requested_time"]))
    print("Best window: {}".format(result["best_window"]))
    print("Decision: {}".format(result["decision"]))
    print("Score: {} / 100".format(result["score"]))
    print("")
    print("Weather at selected time:")
    print("- Temperature: {:.1f} C".format(float(weather.get("temperature_c") or 0.0)))
    print("- Rain: {:.2f} mm/h".format(float(weather.get("precipitation_mm") or 0.0)))
    print("- Wind: {:.1f} km/h".format(float(weather.get("wind_speed_kmh") or 0.0)))
    print("- Gusts: {:.1f} km/h".format(float(weather.get("wind_gust_kmh") or 0.0)))
    print("- Cloud cover: {:.0f}%".format(float(weather.get("cloud_cover_pct") or 0.0)))
    if weather.get("uv_index") is not None:
        print("- UV index: {:.1f}".format(float(weather.get("uv_index") or 0.0)))
    print("")
    print("Action plan:")
    plan = result.get("action_plan") or {}
    print("- {}".format(plan.get("primary_action", "Review conditions before leaving.")))
    for label, key in [("Timing", "timing"), ("Gear", "gear"), ("Risk handling", "risk_mitigation")]:
        items = plan.get(key) or []
        if items:
            print("{}:".format(label))
            for item in items:
                print("- {}".format(item))
    print("")
    print("Risks:")
    if result["risks"]:
        for risk in result["risks"]:
            print("- {}".format(risk))
    else:
        print("- No major weather risks detected in this window.")
    print("")
    print("Recommendation:")
    print(result["recommendation"])


def main() -> int:
    args = parse_args()
    if args.locations:
        display_locations()
        return 0

    args = prompt_for_missing(args)
    try:
        result = plan_activity(args.location, args.date_time, args.activity, window_hours=args.window)
    except Exception as exc:
        print("Error: {}".format(exc), file=sys.stderr)
        return 1

    display_result(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
