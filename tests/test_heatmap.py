import datetime

from fastapi.testclient import TestClient

from weather_agent import app as app_module
from weather_agent import service


def test_nearby_locations_endpoint(monkeypatch) -> None:
    monkeypatch.setattr(
        app_module,
        "nearby_activity_locations_response",
        lambda location_query, activity_text, limit=12: {
            "activity": activity_text,
            "count": 1,
            "center": {"name": location_query, "latitude": 1, "longitude": 2},
            "points": [{"name": "Nearby Course", "latitude": 1.1, "longitude": 2.1}],
        },
    )

    client = TestClient(app_module.app)
    response = client.post("/api/nearby-locations", json={"location": "Muirfield", "activity": "golf"})

    assert response.status_code == 200
    assert response.json()["points"][0]["name"] == "Nearby Course"


def test_heatmap_uses_cache_backed_weather(monkeypatch) -> None:
    calls = []
    target = datetime.datetime(2026, 5, 25, 9)

    monkeypatch.setattr(service, "parse_target_datetime", lambda value: target)
    monkeypatch.setattr(service, "_resolve_destination", lambda query: ({"name": query, "latitude": 1, "longitude": 2}, True))
    monkeypatch.setattr(
        service,
        "_nearby_activity_locations",
        lambda center, activity_key: [
            {
                "id": "dest-1",
                "name": "Nearby Course",
                "category": activity_key,
                "latitude": 1.1,
                "longitude": 2.1,
                "timezone": "UTC",
                "distance_km": 3.2,
            }
        ],
    )

    def fake_weather(location, target_time):
        calls.append(location["id"])
        return {
            "hourly": [
                {
                    "time": target,
                    "temperature_c": 20,
                    "precipitation_mm": 0,
                    "wind_speed_kmh": 4,
                    "wind_gust_kmh": 8,
                    "cloud_cover_pct": 20,
                }
            ],
            "sources": {"cached": True},
        }

    monkeypatch.setattr(service, "_aggregate_weather_with_cache", fake_weather)

    payload = service.score_location_heatmap("2026-05-25 9:00 AM", "golf", location_query="Muirfield")

    assert calls == ["dest-1"]
    assert payload["points"][0]["name"] == "Nearby Course"
    assert payload["points"][0]["cached"] is True


def test_nearby_locations_does_not_fill_with_faraway_records(monkeypatch) -> None:
    monkeypatch.setattr(
        service,
        "list_destination_records",
        lambda limit=3000: [
            {
                "display_name": "Local Tennis Courts",
                "place_type": "tennis",
                "latitude": 34.87,
                "longitude": -111.78,
            },
            {
                "display_name": "Faraway Tennis Club",
                "place_type": "tennis",
                "latitude": 47.26,
                "longitude": -122.45,
            },
        ],
    )

    points = service._nearby_activity_locations(
        {"name": "Sedona", "latitude": 34.8697, "longitude": -111.761},
        "tennis",
        limit=3,
    )

    assert [point["name"] for point in points] == ["Local Tennis Courts"]
