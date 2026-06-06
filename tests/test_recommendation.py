from __future__ import annotations

import datetime
import json
import sys
import types

from weather_agent.activity import ACTIVITY_PROFILES
from weather_agent.recommendation import generate_recommendation


def test_generate_recommendation_sends_full_forecast_window(monkeypatch) -> None:
    captured = {}

    class FakeResponses:
        def create(self, **kwargs):
            captured.update(kwargs)
            return types.SimpleNamespace(output_text="Use the full window.")

    class FakeOpenAI:
        def __init__(self, api_key):
            self.responses = FakeResponses()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))

    selected = {
        "time": datetime.datetime(2026, 6, 7, 9),
        "decision": "GO",
        "temperature_c": 18,
        "precipitation_mm": 0,
        "wind_speed_kmh": 8,
        "wind_gust_kmh": 12,
    }
    forecast_window = [
        selected,
        {
            "time": datetime.datetime(2026, 6, 7, 10),
            "temperature_c": 19,
            "precipitation_mm": 0.2,
            "wind_speed_kmh": 11,
            "wind_gust_kmh": 18,
        },
        {
            "time": datetime.datetime(2026, 6, 7, 11),
            "temperature_c": 20,
            "precipitation_mm": 0.4,
            "wind_speed_kmh": 14,
            "wind_gust_kmh": 24,
        },
    ]

    text = generate_recommendation(
        ACTIVITY_PROFILES["golf"],
        {"name": "Green Lake Pitch & Putt"},
        selected,
        {"score": 82},
        [],
        forecast_window=forecast_window,
    )

    payload = json.loads(captured["input"])
    assert text == "Use the full window."
    assert "full forecast_window" in captured["instructions"]
    assert len(payload["forecast_window"]) == 3
    assert payload["forecast_window"][0]["time"] == "2026-06-07T09:00:00"
    assert payload["forecast_window"][2]["wind_gust_kmh"] == 24

