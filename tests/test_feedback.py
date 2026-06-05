from fastapi.testclient import TestClient

from weather_agent import app as app_module


def test_feedback_endpoint_saves_payload(monkeypatch) -> None:
    saved = []
    monkeypatch.setattr(app_module, "log_user_feedback", lambda payload: saved.append(payload) or True)

    client = TestClient(app_module.app)
    response = client.post(
        "/api/feedback",
        json={
            "feedback_type": "idea",
            "message": "Add surf spots",
            "rating": 5,
            "location": "Maui",
            "activity": "golf",
            "time": "2026-05-25 9:00 AM",
            "window_hours": 4,
            "page_url": "https://example.test",
        },
        headers={"User-Agent": "feedback-test"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert saved[0]["message"] == "Add surf spots"
    assert saved[0]["user_agent"] == "feedback-test"


def test_feedback_endpoint_validates_message() -> None:
    client = TestClient(app_module.app)
    response = client.post("/api/feedback", json={"feedback_type": "general", "message": ""})

    assert response.status_code == 422


def test_homepage_links_to_feedback_without_inline_form() -> None:
    client = TestClient(app_module.app)
    response = client.get("/")

    assert response.status_code == 200
    assert 'href="/feedback"' in response.text
    assert '<option value="tennis">Tennis</option>' in response.text
    assert 'id="feedbackForm"' not in response.text


def test_feedback_page_renders_form() -> None:
    client = TestClient(app_module.app)
    response = client.get("/feedback")

    assert response.status_code == 200
    assert 'id="feedbackForm"' in response.text
    assert "Back to planner" in response.text
