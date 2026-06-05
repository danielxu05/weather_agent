from __future__ import annotations

import re
from typing import Optional


SUPPORTED_LANGUAGES = {"en", "zh"}


ACTIVITY_LABELS = {
    "en": {
        "golf": "golf",
        "hiking": "hiking",
        "tennis": "tennis",
    },
    "zh": {
        "golf": "高尔夫",
        "hiking": "徒步",
        "tennis": "网球",
    },
}


DECISION_LABELS_ZH = {
    "GO": "适合出发",
    "NOT IDEAL": "需要调整",
    "AVOID": "建议避开",
}


COMPONENT_LABELS_ZH = {
    "cloud_cover": "云量",
    "court_wetness": "场地湿滑",
    "freezing_level": "冰冻高度",
    "ground_wetness": "地面湿滑",
    "gusts": "阵风",
    "rain": "降雨",
    "summit_wind": "山顶风",
    "temperature": "温度",
    "visibility": "能见度",
    "wind": "风速",
}


RISK_TRANSLATIONS_ZH = {
    "measurable rain may affect comfort and footing": "有可测降雨，可能影响舒适度和脚下稳定",
    "rain risk increases later in the day": "当天晚些时候降雨风险会上升",
    "wind gusts increase after the selected window": "所选时段之后阵风会增强",
    "wind may affect ball flight": "风可能影响球的飞行",
    "gusts may make club selection inconsistent": "阵风可能让选杆变得不稳定",
    "recent rain may leave the course wet": "近期降雨可能让球场偏湿",
    "wind may affect ball tosses and shot control": "风可能影响抛球和击球控制",
    "gusts may make serves inconsistent": "阵风可能影响发球稳定性",
    "recent rain may leave courts slick": "近期降雨可能让球场湿滑",
    "summit wind may be uncomfortable or exposed": "山顶或开阔地带风感可能明显",
    "low visibility may affect navigation or views": "低能见度可能影响导航和视野",
    "heavy cloud cover may limit views even if visibility is good": "即使能见度尚可，厚云层也可能遮挡景观",
    "freezing level is close to the route elevation": "冰冻高度接近路线海拔",
    "temperature is colder than the ideal range": "气温低于理想范围",
    "temperature is warmer than the ideal range": "气温高于理想范围",
    "UV exposure is high; use sun protection": "紫外线较强，请做好防晒",
}


ACTION_TRANSLATIONS_ZH = {
    "Go only with adjustments": "做好调整后再出发",
    "Reschedule or choose a safer indoor/shorter alternative": "建议改期，或选择更安全的室内/短线替代方案",
    "Keep the selected tee time": "保留当前开球时间",
    "Expect wind to affect club selection and ball flight": "预计风会影响选杆和球的飞行",
    "Choose lower ball flight, club up when hitting into wind, and avoid risky carry shots": "尽量压低弹道，逆风时加一号杆，并避免高风险飞越障碍",
    "Pack rain gloves, towel, waterproof layer, and extra socks": "带上雨天手套、毛巾、防水外层和备用袜子",
    "Watch for wet grips, slower greens, and plugged lies": "留意握把打滑、果岭变慢和球陷入湿地",
    "Bring a light insulating layer for the first holes": "前几洞带一件轻薄保暖层",
    "Use sunscreen, sunglasses, and a brimmed hat": "使用防晒霜、太阳镜和有檐帽",
    "Look for a later tee time with lower rain or wind": "考虑更晚、降雨或风更小的开球时间",
    "Keep the selected court time": "保留当前场地时间",
    "Expect wind to affect tosses, lobs, and high balls": "预计风会影响抛球、吊高球和高球",
    "Favor higher-margin shots and avoid overhitting into gusts": "多选择容错更高的击球，避免在阵风中发力过猛",
    "Bring a towel, extra grip tape, and shoes with reliable traction": "带上毛巾、备用手胶和抓地可靠的鞋",
    "Check court surface for slick spots before full-speed movement": "全速移动前先检查场地是否湿滑",
    "Bring extra water and cooling towel": "多带水和降温毛巾",
    "Bring a warm-up layer for changeovers": "换边时准备一件保暖层",
    "Look for a drier, calmer court time or an indoor court": "考虑更干燥、更少风的时段，或改到室内场",
    "Start at the selected time": "按所选时间出发",
    "Avoid exposed ridges near the windiest part of the window": "风最强时避开暴露山脊",
    "Turn around early if gusts make balance difficult": "如果阵风影响平衡，提前折返",
    "Bring waterproof shell, traction-friendly shoes, and a dry layer": "带上防水外壳、抓地好的鞋和干爽备用层",
    "Prefer a shorter route if trail surfaces are slick": "如果路面湿滑，优先选择更短路线",
    "Bring warm layers, gloves, and a wind shell": "带上保暖层、手套和防风外壳",
    "Use sunscreen, sunglasses, and a hat; reapply during longer hikes": "使用防晒霜、太阳镜和帽子；长线徒步途中记得补涂",
    "Carry offline map/navigation and a headlamp": "携带离线地图/导航和头灯",
    "Stay off complex route-finding terrain if visibility drops": "如果能见度下降，避开需要复杂找路的地形",
    "Pick a lower-elevation or shorter route instead": "改选海拔更低或更短的路线",
    "Standard activity gear is enough for the selected window": "所选时段内标准装备基本够用",
    "Recheck the forecast before leaving": "出发前再确认一次预报",
    "Review the recommendation before leaving": "出发前先查看建议",
    "No special action needed.": "无需特别操作。",
}


ERROR_TRANSLATIONS_ZH = {
    "Target time is required.": "请填写目标时间。",
    "No forecast data is available for the requested time range.": "请求的时间范围暂无天气数据。",
    "No forecast data is available.": "暂无可用天气数据。",
    "No forecast data is available near the requested start time.": "请求的开始时间附近暂无天气数据。",
    "Weather data is temporarily unavailable. Please try again later.": "天气数据暂时不可用，请稍后再试。",
    "Nearby locations are temporarily unavailable. Please try again later.": "附近地点暂时不可用，请稍后再试。",
    "Could not save feedback. Please try again later.": "反馈暂时无法保存，请稍后再试。",
}


def normalize_language(value: Optional[str]) -> str:
    lang = (value or "en").strip().lower()
    if lang.startswith("zh"):
        return "zh"
    return lang if lang in SUPPORTED_LANGUAGES else "en"


def activity_label(activity: str, lang: str = "en") -> str:
    return ACTIVITY_LABELS.get(normalize_language(lang), ACTIVITY_LABELS["en"]).get(activity, activity)


def decision_label(decision: str, lang: str = "en") -> str:
    if normalize_language(lang) == "zh":
        return DECISION_LABELS_ZH.get(decision, decision)
    return decision


def component_label(name: str, lang: str = "en") -> str:
    if normalize_language(lang) == "zh":
        return COMPONENT_LABELS_ZH.get(name, name)
    return name


def translate_error(message: str, lang: str = "en") -> str:
    if normalize_language(lang) != "zh":
        return message
    if message.startswith("Unknown activity"):
        return "未知活动。请选择：高尔夫、徒步或网球。"
    if message.startswith("Use a date/time like"):
        return "请使用日期选择器，或输入类似“2026-05-17 9:00 AM”“5/17 9”“May 17 at 4pm”的时间。"
    if message.startswith("Invalid time"):
        return "时间格式无效，请使用类似“下午4点”或“4:00 PM”的时间。"
    if message.startswith("Could not geocode") or message.startswith("Could not find any location"):
        return "找不到这个地点，请换一个更具体的地点名称。"
    return ERROR_TRANSLATIONS_ZH.get(message, message)


def translate_window(value: str, lang: str = "en") -> str:
    if normalize_language(lang) != "zh":
        return value

    def repl(match: re.Match[str]) -> str:
        hour = int(match.group(1))
        suffix = match.group(2)
        if suffix == "pm" and hour != 12:
            hour += 12
        if suffix == "am" and hour == 12:
            hour = 0
        if hour < 6:
            return "凌晨{}点".format(hour or 12)
        if hour < 12:
            return "上午{}点".format(hour)
        if hour == 12:
            return "中午12点"
        if hour < 18:
            return "下午{}点".format(hour - 12)
        return "晚上{}点".format(hour - 12)

    return re.sub(r"\b(\d{1,2})(am|pm)\b", repl, value)


def translate_text(value: str, lang: str = "en") -> str:
    if normalize_language(lang) != "zh":
        return value
    if value.startswith("Go during "):
        return "建议在{}进行".format(translate_window(value.removeprefix("Go during "), "zh"))
    if value.startswith("Keep the tee time inside "):
        return "开球时间保持在{}内".format(translate_window(value.removeprefix("Keep the tee time inside "), "zh"))
    if value.startswith("Keep the court time inside "):
        return "场地时间保持在{}内".format(translate_window(value.removeprefix("Keep the court time inside "), "zh"))
    if value.startswith("Start at the beginning of "):
        return "建议在{}一开始就出发".format(translate_window(value.removeprefix("Start at the beginning of "), "zh"))
    if value.startswith("NOAA alert: "):
        return "NOAA 天气警报：{}".format(value.removeprefix("NOAA alert: "))
    if value.startswith("rain intensity is above the ") and value.endswith(" comfort threshold"):
        return "降雨强度超过该活动的舒适阈值"
    if value.startswith("This location is tagged as "):
        return "该地点类型与所选活动可能不完全匹配。"
    return ACTION_TRANSLATIONS_ZH.get(value, RISK_TRANSLATIONS_ZH.get(value, value))


def localize_action_plan(plan: Optional[dict], lang: str = "en") -> Optional[dict]:
    if normalize_language(lang) != "zh" or not plan:
        return plan
    return {
        "primary_action": translate_text(plan.get("primary_action", ""), "zh"),
        "timing": [translate_text(item, "zh") for item in plan.get("timing") or []],
        "gear": [translate_text(item, "zh") for item in plan.get("gear") or []],
        "risk_mitigation": [translate_text(item, "zh") for item in plan.get("risk_mitigation") or []],
    }


def localize_result(result: dict, lang: str = "en") -> dict:
    if normalize_language(lang) != "zh":
        return result
    localized = dict(result)
    localized["language"] = "zh"
    localized["activity_label"] = activity_label(str(result.get("activity", "")), "zh")
    localized["decision_label"] = decision_label(str(result.get("decision", "")), "zh")
    localized["best_window"] = translate_window(str(result.get("best_window", "")), "zh")
    localized["risks"] = [translate_text(item, "zh") for item in result.get("risks") or []]
    localized["action_plan"] = localize_action_plan(result.get("action_plan"), "zh")
    localized["component_labels"] = {
        key: component_label(key, "zh") for key in (result.get("component_scores") or {})
    }
    return localized
