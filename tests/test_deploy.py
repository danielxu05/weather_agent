from weather_agent import deploy


def test_golf_records_support_international_defaults(monkeypatch) -> None:
    monkeypatch.setattr(deploy, "_city_state_from_tags", lambda tags, lat, lon, cache, default_state=None: ("St Andrews", default_state))

    records = deploy._golf_records_from_overpass(
        [
            {
                "type": "way",
                "id": 123,
                "center": {"lat": 56.343, "lon": -2.803},
                "tags": {"name": "Old Course"},
            }
        ],
        default_state="Scotland",
        country="GB",
        timezone="Europe/London",
    )

    assert records[0]["display_name"] == "Old Course"
    assert records[0]["place_type"] == "golf"
    assert records[0]["country"] == "GB"
    assert records[0]["region"] == "St Andrews, Scotland"
    assert records[0]["timezone"] == "Europe/London"
    assert records[0]["provider_place_id"] == "osm:way:123"


def test_discover_golf_courses_includes_miniature_golf(monkeypatch) -> None:
    captured = {}

    def fake_fetch(query):
        captured["query"] = query
        return [
            {
                "type": "way",
                "id": 360797740,
                "center": {"lat": 47.6707129, "lon": -122.3409752},
                "tags": {"name": "Green Lake Pitch and Putt", "leisure": "miniature_golf"},
            }
        ]

    monkeypatch.setattr(deploy, "_fetch_overpass", fake_fetch)
    monkeypatch.setattr(deploy, "_city_state_from_tags", lambda tags, lat, lon, cache, default_state=None: ("Seattle", default_state))

    records = deploy.discover_golf_courses(radius_km=3)

    assert '"leisure"="miniature_golf"' in captured["query"]
    assert records[0]["display_name"] == "Green Lake Pitch & Putt"
    assert records[0]["place_type"] == "golf"
    assert records[0]["provider_place_id"] == "osm:way:360797740"


def test_tennis_records_skip_generic_names(monkeypatch) -> None:
    monkeypatch.setattr(deploy, "_city_state_from_tags", lambda tags, lat, lon, cache, default_state=None: ("Seattle", default_state))

    records = deploy._tennis_records_from_overpass(
        [
            {
                "type": "way",
                "id": 456,
                "center": {"lat": 47.575, "lon": -122.3},
                "tags": {"name": "Amy Yee Tennis Center"},
            },
            {
                "type": "way",
                "id": 789,
                "center": {"lat": 47.6, "lon": -122.33},
                "tags": {"name": "Tennis Courts"},
            },
            {
                "type": "way",
                "id": 790,
                "center": {"lat": 47.61, "lon": -122.34},
                "tags": {"name": "Tennis Court 1"},
            },
        ]
    )

    assert len(records) == 1
    assert records[0]["display_name"] == "Amy Yee Tennis Center"
    assert records[0]["place_type"] == "tennis"
    assert records[0]["provider_place_id"] == "osm:way:456"


def test_seedable_destination_records_reads_destination_db(monkeypatch) -> None:
    monkeypatch.setattr(
        deploy,
        "list_destination_records",
        lambda limit: [
            {"display_name": "YMCA Tennis", "place_type": "tennis"},
            {"display_name": "Mount Si", "place_type": "hiking"},
            {"display_name": "General Park", "place_type": "park"},
            {"display_name": "Duplicate YMCA Tennis", "place_type": "tennis"},
        ],
    )

    assert deploy._seedable_destination_records(limit=2) == [("YMCA Tennis", "tennis"), ("Mount Si", "hiking")]
    assert deploy._seedable_destination_records(limit=2, activity_filter="tennis") == [
        ("YMCA Tennis", "tennis"),
        ("Duplicate YMCA Tennis", "tennis"),
    ]


def test_seed_cache_uses_destination_activity(monkeypatch) -> None:
    planned = []
    monkeypatch.setenv("CACHE_SEED_ENABLED", "true")
    monkeypatch.setattr(deploy, "cache_enabled", lambda: True)
    monkeypatch.setattr(deploy, "init_cache_schema", lambda: True)
    monkeypatch.setattr(deploy, "_seedable_destination_records", lambda limit, activity_filter=None: [("YMCA Tennis", "tennis")])
    monkeypatch.setattr(deploy, "warm_weather_cache", lambda destination, start_time: planned.append((destination, start_time)))

    assert deploy.seed_cache(limit=1) == 0
    assert planned[0][0] == "YMCA Tennis"
