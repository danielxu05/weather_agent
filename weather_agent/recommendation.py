from __future__ import annotations

import json
import os
from typing import List, Optional

from .activity import ActivityProfile, build_recommendation


def _fallback_recommendation(profile: ActivityProfile, selected: dict, rating: dict, risks: List[str], alerts: Optional[List[dict]] = None) -> str:
    base = build_recommendation(profile, selected, rating, risks)
    alerts = alerts or []
    if alerts:
        alert_names = ", ".join(sorted(set(str(alert.get("event")) for alert in alerts if alert.get("event"))))
        if alert_names:
            return "{} NOAA alerts are active: {}.".format(base, alert_names)
    return base


def generate_recommendation(profile: ActivityProfile, location: dict, selected: dict, rating: dict, risks: List[str], alerts: Optional[List[dict]] = None) -> str:
    """Generate the user-facing recommendation.

    The LLM explains already-computed weather logic; it does not calculate the
    score. If the OpenAI SDK/key is missing, deterministic text is returned.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return _fallback_recommendation(profile, selected, rating, risks, alerts)

    try:
        from openai import OpenAI
    except ImportError:
        return _fallback_recommendation(profile, selected, rating, risks, alerts)

    payload = {
        "activity": profile.key,
        "location": location.get("name"),
        "score": rating["score"],
        "decision": selected.get("decision"),
        "selected_time": selected["time"].isoformat(),
        "weather": {
            "temperature_c": selected.get("temperature_c"),
            "precipitation_mm": selected.get("precipitation_mm"),
            "wind_speed_kmh": selected.get("wind_speed_kmh"),
            "wind_gust_kmh": selected.get("wind_gust_kmh"),
            "cloud_cover_pct": selected.get("cloud_cover_pct"),
            "uv_index": selected.get("uv_index"),
            "visibility_m": selected.get("visibility_m"),
            "freezing_level_m": selected.get("freezing_level_m"),
        },
        "risks": risks,
        "alerts": alerts or [],
    }

    instructions = (
        "You are an outdoor decision copilot. Explain the provided weather score and risks in plain language. "
        "Do not recalculate the score. The decision field is authoritative: use exactly that decision and do not "
        "describe the plan as GO, NOT IDEAL, or AVOID unless it matches the decision field. "
        "Do not call visibility poor when visibility_m is 10000 or higher. High cloud cover and moderate UV can coexist. "
        "Keep the answer to two concise sentences with a concrete action."
    )
    try:
        client = OpenAI(api_key=api_key)
        response = client.responses.create(
            model=os.getenv("OPENAI_MODEL", "gpt-5.4-mini"),
            instructions=instructions,
            input=json.dumps(payload, indent=2, sort_keys=True),
        )
        text = getattr(response, "output_text", None)
        if text:
            return text.strip()
    except Exception:
        return _fallback_recommendation(profile, selected, rating, risks, alerts)

    return _fallback_recommendation(profile, selected, rating, risks, alerts)
