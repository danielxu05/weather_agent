from weather_agent.destination_search import DestinationSuggestionIndex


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
