from weather_agent.cache import get_forecast_cache_ttl_minutes, normalize_destination_name


def test_normalize_destination_name() -> None:
    assert normalize_destination_name("  Yosemite   National Park  ") == "yosemite national park"


def test_forecast_cache_ttl_rules() -> None:
    assert get_forecast_cache_ttl_minutes(3) == 30
    assert get_forecast_cache_ttl_minutes(12) == 60
    assert get_forecast_cache_ttl_minutes(48) == 180
    assert get_forecast_cache_ttl_minutes(120) == 720
    assert get_forecast_cache_ttl_minutes(200) == 1440
