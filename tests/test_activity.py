from __future__ import annotations

import datetime

from weather_agent.activity import ACTIVITY_PROFILES, build_action_plan, choose_best_window, choose_requested_window, decision_label, rate_conditions
from weather_agent.locations import resolve_known_location
from weather_agent.service import parse_target_datetime


def test_resolve_known_location_alias() -> None:
    location = resolve_known_location("mt si")
    assert location["name"] == "Mount Si"
    assert location["terrain"] == "mountain"


def test_resolve_green_lake_pitch_and_putt() -> None:
    location = resolve_known_location("Green Lake Pitch & Putt")
    assert location["name"] == "Green Lake Pitch & Putt"
    assert location["category"] == "golf"


def test_resolve_green_lake_defaults_to_pitch_and_putt() -> None:
    location = resolve_known_location("green lake")
    assert location["name"] == "Green Lake Pitch & Putt"
    assert location["category"] == "golf"


def test_parse_simple_relative_time() -> None:
    now = datetime.datetime(2026, 5, 16, 12, 0)
    target = parse_target_datetime("tomorrow morning", now=now)
    assert target == datetime.datetime(2026, 5, 17, 8, 0)


def test_parse_iso_date_with_pm_time() -> None:
    target = parse_target_datetime("2026-05-17 4:00 PM")
    assert target == datetime.datetime(2026, 5, 17, 16, 0)


def test_parse_iso_date_with_am_time() -> None:
    target = parse_target_datetime("2026-05-17 12:30 AM")
    assert target == datetime.datetime(2026, 5, 17, 0, 30)


def test_parse_slash_date_with_loose_time() -> None:
    now = datetime.datetime(2026, 5, 16, 12, 0)
    target = parse_target_datetime("5/17 9", now=now)
    assert target == datetime.datetime(2026, 5, 17, 9, 0)


def test_parse_month_name_with_time() -> None:
    now = datetime.datetime(2026, 5, 16, 12, 0)
    target = parse_target_datetime("May 17 at 4pm", now=now)
    assert target == datetime.datetime(2026, 5, 17, 16, 0)


def test_parse_time_only_rolls_forward_if_past() -> None:
    now = datetime.datetime(2026, 5, 16, 12, 0)
    target = parse_target_datetime("9am", now=now)
    assert target == datetime.datetime(2026, 5, 17, 9, 0)


def test_parse_weekday_abbreviation() -> None:
    now = datetime.datetime(2026, 5, 16, 12, 0)
    target = parse_target_datetime("next sun 7:30am", now=now)
    assert target == datetime.datetime(2026, 5, 17, 7, 30)


def test_parse_time_snaps_to_half_hour() -> None:
    target = parse_target_datetime("2026-05-17 9:17 AM")
    assert target == datetime.datetime(2026, 5, 17, 9, 30)


def test_parse_time_snaps_up_to_next_hour() -> None:
    target = parse_target_datetime("2026-05-17 9:50 AM")
    assert target == datetime.datetime(2026, 5, 17, 10, 0)


def test_golf_score_penalizes_wind_and_rain() -> None:
    profile = ACTIVITY_PROFILES["golf"]
    good = {
        "time": datetime.datetime(2026, 5, 17, 9),
        "temperature_c": 18,
        "precipitation_mm": 0,
        "wind_speed_kmh": 5,
        "wind_gust_kmh": 10,
        "cloud_cover_pct": 40,
    }
    bad = dict(good, precipitation_mm=1.0, wind_speed_kmh=30, wind_gust_kmh=45)

    assert rate_conditions(profile, good)["score"] > rate_conditions(profile, bad)["score"]


def test_tennis_score_penalizes_wet_windy_courts() -> None:
    profile = ACTIVITY_PROFILES["tennis"]
    good = {
        "time": datetime.datetime(2026, 5, 17, 9),
        "temperature_c": 20,
        "precipitation_mm": 0,
        "wind_speed_kmh": 6,
        "wind_gust_kmh": 10,
        "cloud_cover_pct": 30,
    }
    bad = dict(good, precipitation_mm=0.5, wind_speed_kmh=24, wind_gust_kmh=36)

    good_rating = rate_conditions(profile, good, [good])
    bad_rating = rate_conditions(profile, bad, [bad, bad, bad])

    assert good_rating["score"] > bad_rating["score"]
    assert "court_wetness" in bad_rating["component_scores"]


def test_choose_best_window_returns_decision_and_risks() -> None:
    profile = ACTIVITY_PROFILES["hiking"]
    target = datetime.datetime(2026, 5, 17, 7)
    forecast = [
        {
            "time": datetime.datetime(2026, 5, 17, 6),
            "temperature_c": 12,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 8,
            "wind_gust_kmh": 12,
            "cloud_cover_pct": 30,
            "visibility_m": 16000,
            "freezing_level_m": 2200,
            "elevation_m": 1200,
            "terrain": "mountain",
        },
        {
            "time": datetime.datetime(2026, 5, 17, 10),
            "temperature_c": 10,
            "precipitation_mm": 1.2,
            "wind_speed_kmh": 28,
            "wind_gust_kmh": 55,
            "cloud_cover_pct": 100,
            "visibility_m": 2000,
            "freezing_level_m": 1100,
            "elevation_m": 1200,
            "terrain": "mountain",
        },
    ]

    best = choose_best_window(forecast, profile, target, window_hours=4)
    assert best["decision"] == decision_label(best["rating"]["score"])
    assert best["point"]["time"] == datetime.datetime(2026, 5, 17, 6)
    assert isinstance(best["risks"], list)


def test_best_window_uses_requested_duration() -> None:
    profile = ACTIVITY_PROFILES["golf"]
    target = datetime.datetime(2026, 5, 17, 16)
    forecast = [
        {
            "time": datetime.datetime(2026, 5, 17, 16),
            "temperature_c": 18,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 5,
            "wind_gust_kmh": 8,
            "cloud_cover_pct": 30,
        }
    ]

    best = choose_best_window(forecast, profile, target, window_hours=6)
    assert best["best_window"] == "4pm - 10pm"


def test_requested_window_starts_at_requested_time_even_if_later_hour_scores_better() -> None:
    profile = ACTIVITY_PROFILES["golf"]
    target = datetime.datetime(2026, 5, 17, 16)
    forecast = [
        {
            "time": datetime.datetime(2026, 5, 17, 16),
            "temperature_c": 12,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 15,
            "wind_gust_kmh": 22,
            "cloud_cover_pct": 80,
        },
        {
            "time": datetime.datetime(2026, 5, 17, 17),
            "temperature_c": 18,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 5,
            "wind_gust_kmh": 8,
            "cloud_cover_pct": 30,
        },
    ]

    selected = choose_requested_window(forecast, profile, target, window_hours=4)
    assert selected["point"]["time"] == target
    assert selected["best_window"] == "4pm - 8pm"


def test_high_uv_adds_risk() -> None:
    profile = ACTIVITY_PROFILES["hiking"]
    target = datetime.datetime(2026, 5, 17, 12)
    forecast = [
        {
            "time": target,
            "temperature_c": 18,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 6,
            "wind_gust_kmh": 10,
            "cloud_cover_pct": 20,
            "visibility_m": 16000,
            "freezing_level_m": 2400,
            "elevation_m": 1000,
            "terrain": "mountain",
            "uv_index": 7.2,
        }
    ]

    selected = choose_requested_window(forecast, profile, target, window_hours=4)
    assert "UV exposure is high; use sun protection" in selected["risks"]


def test_high_cloud_does_not_reduce_good_visibility_score() -> None:
    profile = ACTIVITY_PROFILES["hiking"]
    conditions = {
        "time": datetime.datetime(2026, 5, 17, 16),
        "temperature_c": 18,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 5,
        "wind_gust_kmh": 8,
        "cloud_cover_pct": 95,
        "visibility_m": 20000,
        "freezing_level_m": 2400,
        "elevation_m": 1000,
        "terrain": "mountain",
        "uv_index": 4,
    }

    rating = rate_conditions(profile, conditions)
    assert rating["component_scores"]["visibility"] == 1.0


def test_hiking_action_plan_includes_sun_protection_for_uv() -> None:
    profile = ACTIVITY_PROFILES["hiking"]
    point = {
        "time": datetime.datetime(2026, 5, 17, 12),
        "temperature_c": 18,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 6,
        "wind_gust_kmh": 10,
        "cloud_cover_pct": 20,
        "visibility_m": 16000,
        "freezing_level_m": 2400,
        "elevation_m": 1000,
        "terrain": "mountain",
        "uv_index": 7.2,
    }
    rating = rate_conditions(profile, point)

    plan = build_action_plan(profile, point, rating, ["UV exposure is high; use sun protection"], "12pm - 4pm")

    assert plan["primary_action"] == "Go during 12pm - 4pm"
    assert any("sunscreen" in item.lower() for item in plan["gear"])


def test_golf_action_plan_includes_wind_adjustment() -> None:
    profile = ACTIVITY_PROFILES["golf"]
    point = {
        "time": datetime.datetime(2026, 5, 17, 12),
        "temperature_c": 18,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 18,
        "wind_gust_kmh": 30,
        "cloud_cover_pct": 20,
        "uv_index": 4.0,
    }
    rating = rate_conditions(profile, point)

    plan = build_action_plan(profile, point, rating, ["wind may affect ball flight"], "12pm - 4pm")

    assert any("club" in item.lower() or "ball flight" in item.lower() for item in plan["risk_mitigation"])


def test_tennis_action_plan_includes_court_surface_check() -> None:
    profile = ACTIVITY_PROFILES["tennis"]
    point = {
        "time": datetime.datetime(2026, 5, 17, 12),
        "temperature_c": 18,
        "precipitation_mm": 0.2,
        "wind_speed_kmh": 8,
        "wind_gust_kmh": 12,
        "cloud_cover_pct": 20,
        "uv_index": 4.0,
    }
    rating = rate_conditions(profile, point, [point, point])

    plan = build_action_plan(profile, point, rating, ["recent rain may leave courts slick"], "12pm - 4pm")

    assert any("court surface" in item.lower() or "slick" in item.lower() for item in plan["risk_mitigation"])
