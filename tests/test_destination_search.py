from weather_agent import destination_search
from weather_agent.destination_search import DestinationSuggestionIndex


def test_destination_suggestion_empty_query_returns_no_results() -> None:
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "1",
                "display_name": "The Bellevue Golf Course",
                "place_type": "golf",
                "city": "Bellevue",
                "state": "WA",
            }
        ]
    )

    assert index.suggest("", limit=5) == []
    assert index.suggest("   ", limit=5) == []


def test_destination_suggestion_matches_city_prefix() -> None:
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "1",
                "display_name": "The Bellevue Golf Course",
                "place_type": "golf",
                "city": "Bellevue",
                "state": "WA",
                "latitude": 47.65,
                "longitude": -122.14,
            }
        ]
    )

    suggestions = index.suggest("belle", limit=5)

    assert suggestions[0]["label"] == "The Bellevue Golf Course - Bellevue, WA"


def test_destination_suggestion_matches_middle_token_phrase() -> None:
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "1",
                "display_name": "The Golf Club at Newcastle",
                "place_type": "golf",
                "city": "Newcastle",
                "state": "WA",
            }
        ]
    )

    suggestions = index.suggest("golf club", limit=5)

    assert suggestions[0]["destination"] == "The Golf Club at Newcastle"


def test_destination_suggestion_matches_pitch_and_putt_variants() -> None:
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "1",
                "display_name": "Green Lake Pitch & Putt",
                "place_type": "golf",
                "city": "Seattle",
                "state": "WA",
            }
        ]
    )

    assert index.suggest("green lake pitch & putt", limit=5)[0]["destination"] == "Green Lake Pitch & Putt"
    assert index.suggest("green lake pitch and putt", limit=5)[0]["destination"] == "Green Lake Pitch & Putt"
    assert index.suggest("green lake pitch putt", limit=5)[0]["destination"] == "Green Lake Pitch & Putt"


def test_static_destination_index_round_trips(tmp_path, monkeypatch) -> None:
    output_path = tmp_path / "destination_index.json"
    monkeypatch.setattr(
        destination_search,
        "list_destination_records",
        lambda limit=3000: [
            {
                "id": "1",
                "display_name": "Shenyang Century Golf Club",
                "place_type": "golf",
                "city": "Shenyang",
                "state": "Liaoning",
                "country": "CN",
            }
        ],
    )

    destination_search.build_static_destination_index(output_path)
    loaded = DestinationSuggestionIndex.from_payload(destination_search.json.loads(output_path.read_text()))

    suggestions = loaded.suggest("shen", limit=5)

    assert suggestions[0]["destination"] == "Shenyang Century Golf Club"


def test_destination_suggestion_matches_chinese_city_and_region_prefix() -> None:
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "1",
                "display_name": "Shenyang Century Golf Club",
                "place_type": "golf",
                "city": "Shenyang",
                "state": "Liaoning",
                "country": "CN",
            }
        ]
    )

    assert index.suggest("沈", limit=5)[0]["destination"] == "Shenyang Century Golf Club"
    assert index.suggest("沈阳", limit=5)[0]["destination"] == "Shenyang Century Golf Club"
    assert index.suggest("辽宁", limit=5)[0]["destination"] == "Shenyang Century Golf Club"


def test_destination_suggestion_prioritizes_requested_activity_and_dedupes() -> None:
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "city-1",
                "display_name": "沈阳",
                "place_type": "general",
                "city": "沈阳",
                "state": "辽宁",
            },
            {
                "id": "city-2",
                "display_name": "沈阳",
                "place_type": "general",
                "city": "沈阳",
                "state": "辽宁",
            },
            {
                "id": "golf-1",
                "display_name": "沈阳世纪高尔夫俱乐部",
                "place_type": "golf",
                "city": "沈阳市",
                "state": "辽宁省",
            },
        ]
    )

    suggestions = index.suggest("沈阳", limit=5, activity="golf")

    assert suggestions[0]["destination"] == "沈阳世纪高尔夫俱乐部"
    assert [item["destination"] for item in suggestions].count("沈阳") == 1


def test_get_index_prefers_static_index(tmp_path, monkeypatch) -> None:
    output_path = tmp_path / "destination_index.json"
    index = DestinationSuggestionIndex.build(
        [
            {
                "id": "1",
                "display_name": "Shenyang Century Golf Club",
                "place_type": "golf",
                "city": "Shenyang",
                "state": "Liaoning",
            }
        ]
    )
    output_path.write_text(destination_search.json.dumps(index.to_payload()), encoding="utf-8")
    monkeypatch.setenv("DESTINATION_STATIC_INDEX_PATH", str(output_path))
    monkeypatch.setattr(destination_search, "_INDEX_CACHE", None)
    monkeypatch.setattr(
        destination_search,
        "list_destination_records",
        lambda limit=3000: (_ for _ in ()).throw(AssertionError("database should not be queried")),
    )

    suggestions = destination_search.suggest_destinations("liao", limit=5)

    assert suggestions[0]["destination"] == "Shenyang Century Golf Club"
