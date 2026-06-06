from __future__ import annotations

import json
import os
from typing import List, Optional

from .activity import ActivityProfile, build_recommendation
from .i18n import normalize_language, translate_text


def _fallback_recommendation(profile: ActivityProfile, selected: dict, rating: dict, risks: List[str], alerts: Optional[List[dict]] = None, lang: str = "en") -> str:
    base = build_recommendation(profile, selected, rating, risks)
    if normalize_language(lang) == "zh":
        score = rating["score"]
        if score >= 75:
            lead = "天气条件适合这次活动。"
        elif score >= 45:
            lead = "天气条件可用，但需要围绕主要风险做调整。"
        else:
            lead = "当前天气条件不太适合这次活动。"

        if profile.key == "golf":
            action = "可以保留开球时间" if score >= 75 else "建议考虑换一个开球时间"
        elif profile.key == "tennis":
            action = "可以保留场地时间" if score >= 75 else "建议考虑换时段或改到室内场"
        else:
            action = "建议早点出发并带好保暖层" if score >= 75 else "建议缩短路线或选择风险更低的时段"

        if risks:
            return "{}{}；重点留意{}。".format(lead, action, "、".join(translate_text(risk, "zh") for risk in risks[:2]))
        return "{}{}。".format(lead, action)

    alerts = alerts or []
    if alerts:
        alert_names = ", ".join(sorted(set(str(alert.get("event")) for alert in alerts if alert.get("event"))))
        if alert_names:
            return "{} NOAA alerts are active: {}.".format(base, alert_names)
    return base


def _serialize_forecast_point(point: dict) -> dict:
    time_value = point.get("time")
    return {
        "time": time_value.isoformat() if hasattr(time_value, "isoformat") else time_value,
        "temperature_c": point.get("temperature_c"),
        "precipitation_mm": point.get("precipitation_mm"),
        "precipitation_probability_pct": point.get("precipitation_probability_pct"),
        "wind_speed_kmh": point.get("wind_speed_kmh"),
        "wind_gust_kmh": point.get("wind_gust_kmh"),
        "cloud_cover_pct": point.get("cloud_cover_pct"),
        "humidity_pct": point.get("humidity_pct"),
        "uv_index": point.get("uv_index"),
        "visibility_m": point.get("visibility_m"),
        "freezing_level_m": point.get("freezing_level_m"),
    }


def generate_recommendation(
    profile: ActivityProfile,
    location: dict,
    selected: dict,
    rating: dict,
    risks: List[str],
    alerts: Optional[List[dict]] = None,
    lang: str = "en",
    forecast_window: Optional[List[dict]] = None,
) -> str:
    """Generate the user-facing recommendation.

    The LLM explains already-computed weather logic; it does not calculate the
    score. If the OpenAI SDK/key is missing, deterministic text is returned.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return _fallback_recommendation(profile, selected, rating, risks, alerts, lang)

    try:
        from openai import OpenAI
    except ImportError:
        return _fallback_recommendation(profile, selected, rating, risks, alerts, lang)

    forecast_window = forecast_window or [selected]
    payload = {
        "activity": profile.key,
        "location": location.get("name"),
        "score": rating["score"],
        "decision": selected.get("decision"),
        "selected_time": selected["time"].isoformat(),
        "forecast_window": [_serialize_forecast_point(point) for point in forecast_window],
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

    if normalize_language(lang) == "zh":
        instructions = (
            "You are an outdoor decision copilot. Explain the provided weather score and risks in Simplified Chinese. "
            "Do not recalculate the score. The decision field is authoritative: use that decision, but explain it naturally. "
            "Analyze the full forecast_window across the selected activity window, not only selected_time. "
            "Do not call visibility poor when visibility_m is 10000 or higher. High cloud cover and moderate UV can coexist. "
            "Keep the answer to two concise Chinese sentences with a concrete action."
        )
    else:
        instructions = (
            "You are an outdoor decision copilot. Explain the provided weather score and risks in plain language. "
            "Do not recalculate the score. The decision field is authoritative: use exactly that decision and do not "
            "describe the plan as GO, NOT IDEAL, or AVOID unless it matches the decision field. "
            "Analyze the full forecast_window across the selected activity window, not only selected_time. "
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
        return _fallback_recommendation(profile, selected, rating, risks, alerts, lang)

    return _fallback_recommendation(profile, selected, rating, risks, alerts, lang)
