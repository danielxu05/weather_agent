from weather_agent import cache
from weather_agent.cache import get_forecast_cache_ttl_minutes, normalize_destination_name


def test_normalize_destination_name() -> None:
    assert normalize_destination_name("  Yosemite   National Park  ") == "yosemite national park"


def test_forecast_cache_ttl_rules() -> None:
    assert get_forecast_cache_ttl_minutes(3) == 30
    assert get_forecast_cache_ttl_minutes(12) == 60
    assert get_forecast_cache_ttl_minutes(48) == 180
    assert get_forecast_cache_ttl_minutes(120) == 720
    assert get_forecast_cache_ttl_minutes(200) == 1440


def test_list_destination_records_paginates_insforge(monkeypatch) -> None:
    calls = []

    def fake_insforge_request(method: str, path: str, **kwargs: object) -> dict:
        calls.append(path)
        if "offset=0" in path:
            return {"data": [{"id": str(index), "display_name": "Course {}".format(index)} for index in range(1000)]}
        if "offset=1000" in path:
            return {"data": [{"id": "1000", "display_name": "Course 1000"}]}
        return {"data": []}

    monkeypatch.setattr(cache, "_insforge_configured", lambda: True)
    monkeypatch.setattr(cache, "_database_url", lambda: None)
    monkeypatch.setattr(cache, "_insforge_request", fake_insforge_request)

    records = cache.list_destination_records(limit=1500)

    assert len(records) == 1001
    assert records[-1]["display_name"] == "Course 1000"
    assert len(calls) == 2


def test_log_user_feedback_writes_insforge_payload(monkeypatch) -> None:
    calls = []

    def fake_insforge_request(method: str, path: str, **kwargs: object) -> dict:
        calls.append((method, path, kwargs))
        return {}

    monkeypatch.setattr(cache, "_insforge_configured", lambda: True)
    monkeypatch.setattr(cache, "_database_url", lambda: None)
    monkeypatch.setattr(cache, "_insforge_request", fake_insforge_request)

    assert cache.log_user_feedback(
        {
            "feedback_type": "bug",
            "message": "Map felt slow",
            "email": "",
            "rating": 3,
            "location": "Muirfield",
            "activity": "golf",
            "time": "2026-05-25 9:00 AM",
            "window_hours": 4,
            "page_url": "https://www.planwithweather.com",
            "user_agent": "test-agent",
        }
    )

    method, path, kwargs = calls[0]
    assert method == "POST"
    assert "user_feedback" in path
    assert '"message": "Map felt slow"' in kwargs["data"]
    assert '"email": null' in kwargs["data"]
