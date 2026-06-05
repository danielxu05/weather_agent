from __future__ import annotations

import os
from typing import Literal, Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .cache import log_user_feedback
from .i18n import normalize_language, translate_error
from .locations import list_known_locations
from .destination_search import refresh_destination_index, suggest_destinations, warm_destination_index
from .service import forecast_api_response, nearby_activity_locations_response, plan_activity, score_location_heatmap


class ActivityPlanRequest(BaseModel):
    location: str = Field(..., example="Mount Si")
    time: str = Field(..., example="Saturday 7am")
    activity: str = Field(..., example="hiking")
    window_hours: Optional[int] = Field(4, ge=1, le=12)
    language: Optional[Literal["en", "zh"]] = Field(None)


class HeatmapRequest(BaseModel):
    location: Optional[str] = Field(None, example="Mount Si")
    time: str = Field(..., example="2026-05-17 4:00 PM")
    activity: str = Field(..., example="hiking")
    window_hours: Optional[int] = Field(4, ge=1, le=12)
    language: Optional[Literal["en", "zh"]] = Field(None)


class NearbyLocationsRequest(BaseModel):
    location: Optional[str] = Field(None, example="Mount Si")
    activity: str = Field(..., example="hiking")
    limit: Optional[int] = Field(12, ge=1, le=20)
    language: Optional[Literal["en", "zh"]] = Field(None)


class ForecastRequest(BaseModel):
    destination: str = Field(..., min_length=1, example="Yosemite National Park")
    activityType: str = Field(..., min_length=1, example="hiking")
    startTime: str = Field(..., min_length=1, example="2026-05-23T08:00:00-07:00")
    endTime: Optional[str] = Field(None, example="2026-05-23T14:00:00-07:00")
    language: Optional[Literal["en", "zh"]] = Field(None)


class FeedbackRequest(BaseModel):
    feedback_type: Literal["general", "bug", "idea", "wrong_weather"] = Field("general")
    message: str = Field(..., min_length=3, max_length=2000)
    email: Optional[str] = Field(None, max_length=254)
    rating: Optional[int] = Field(None, ge=1, le=5)
    location: Optional[str] = Field(None, max_length=200)
    activity: Optional[str] = Field(None, max_length=40)
    time: Optional[str] = Field(None, max_length=120)
    window_hours: Optional[int] = Field(None, ge=1, le=12)
    page_url: Optional[str] = Field(None, max_length=500)


app = FastAPI(
    title="Outdoor Weather Agent MVP",
    description="Decision-focused outdoor weather recommendations for Seattle-area hiking and golf.",
    version="0.1.0",
)


@app.on_event("startup")
def startup() -> None:
    warm_destination_index()


def _language_from_geo(
    explicit_language: Optional[str] = None,
    x_vercel_ip_country: Optional[str] = None,
    cf_ipcountry: Optional[str] = None,
    x_country_code: Optional[str] = None,
) -> str:
    if explicit_language:
        return normalize_language(explicit_language)
    country_codes = [x_vercel_ip_country, cf_ipcountry, x_country_code]
    if any(isinstance(code, str) and code.strip().upper() == "CN" for code in country_codes):
        return "zh"
    return "en"


@app.get("/", response_class=HTMLResponse)
def homepage(
    x_vercel_ip_country: Optional[str] = Header(None, alias="X-Vercel-IP-Country"),
    cf_ipcountry: Optional[str] = Header(None, alias="CF-IPCountry"),
    x_country_code: Optional[str] = Header(None, alias="X-Country-Code"),
) -> HTMLResponse:
    if _language_from_geo(
        x_vercel_ip_country=x_vercel_ip_country,
        cf_ipcountry=cf_ipcountry,
        x_country_code=x_country_code,
    ) == "zh":
        return homepage_zh()
    return HTMLResponse(
        content="""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Outdoor Weather Agent</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>
    :root {
      color-scheme: light;
      --bg: #f6f7f2;
      --ink: #17211b;
      --muted: #657069;
      --line: #d9ded7;
      --panel: #ffffff;
      --accent: #1f7a4d;
      --accent-dark: #16583a;
      --yellow: #bc7a00;
      --red: #a12828;
      --blue: #28698f;
      --state: var(--accent);
      --state-soft: #edf6f1;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background:
        linear-gradient(180deg, #ffffff 0, var(--bg) 360px),
        var(--bg);
      color: var(--ink);
      font: 16px/1.5 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    main {
      width: min(1180px, calc(100% - 32px));
      margin: 0 auto;
      padding: 28px 0 48px;
    }
    header {
      display: flex;
      justify-content: space-between;
      gap: 24px;
      align-items: end;
      margin-bottom: 20px;
    }
    .header-actions {
      display: flex;
      gap: 10px;
      align-items: center;
      flex: 0 0 auto;
    }
    .feedback-link {
      display: inline-grid;
      place-items: center;
      min-height: 40px;
      padding: 0 14px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
      color: var(--accent-dark);
      font-size: 0.9rem;
      font-weight: 800;
      text-decoration: none;
      box-shadow: 0 1px 0 rgb(23 33 27 / 4%);
    }
    .feedback-link:hover {
      background: var(--state-soft);
      color: var(--state);
    }
    .language-menu {
      position: relative;
    }
    .language-button {
      display: inline-grid;
      place-items: center;
      min-height: 40px;
      padding: 0 14px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
      color: var(--accent-dark);
      font-size: 0.9rem;
      font-weight: 800;
      cursor: default;
      box-shadow: 0 1px 0 rgb(23 33 27 / 4%);
    }
    .language-list {
      position: absolute;
      top: calc(100% + 6px);
      right: 0;
      z-index: 1500;
      display: none;
      min-width: 128px;
      padding: 6px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: rgb(255 255 255 / 98%);
      box-shadow: 0 18px 44px rgb(23 33 27 / 16%);
    }
    .language-menu:hover .language-list,
    .language-menu:focus-within .language-list {
      display: grid;
      gap: 4px;
    }
    .language-list a {
      display: block;
      padding: 8px 10px;
      border-radius: 6px;
      color: var(--ink);
      font-size: 0.9rem;
      font-weight: 750;
      text-decoration: none;
      white-space: nowrap;
    }
    .language-list a:hover,
    .language-list a.is-active {
      background: var(--state-soft);
      color: var(--state);
    }
    h1 {
      margin: 0 0 8px;
      font-size: clamp(2rem, 5vw, 4.25rem);
      line-height: 1;
      letter-spacing: 0;
    }
    h2, h3 {
      margin: 0;
      line-height: 1.15;
      letter-spacing: 0;
    }
    p {
      margin: 0;
      color: var(--muted);
      max-width: 720px;
    }
    a { color: var(--accent-dark); }
    form {
      display: grid;
      grid-template-columns: 1.25fr 0.75fr 1fr 0.55fr 0.45fr;
      gap: 12px;
      align-items: end;
      padding: 16px;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: 0 8px 24px rgb(24 40 30 / 6%);
    }
    label {
      display: grid;
      gap: 6px;
      color: var(--muted);
      font-size: 0.85rem;
      font-weight: 650;
    }
    .location-field {
      position: relative;
    }
    .suggestion-dropdown {
      position: absolute;
      top: calc(100% + 6px);
      left: 0;
      right: 0;
      z-index: 1300;
      display: none;
      max-height: 310px;
      overflow: auto;
      padding: 6px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: rgb(255 255 255 / 98%);
      box-shadow: 0 18px 44px rgb(23 33 27 / 16%);
    }
    .suggestion-dropdown.is-open {
      display: grid;
      gap: 4px;
    }
    .suggestion-option {
      width: 100%;
      min-height: 48px;
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 10px;
      align-items: center;
      padding: 8px 10px;
      border: 0;
      border-radius: 6px;
      background: transparent;
      color: var(--ink);
      text-align: left;
      cursor: pointer;
      font: inherit;
    }
    .suggestion-option:hover,
    .suggestion-option.is-active {
      background: var(--state-soft);
    }
    .suggestion-option strong {
      display: block;
      color: var(--ink);
      font-size: 0.94rem;
      line-height: 1.15;
      overflow-wrap: anywhere;
    }
    .suggestion-option span {
      display: block;
      margin-top: 3px;
      color: var(--muted);
      font-size: 0.78rem;
      font-weight: 650;
      line-height: 1.15;
    }
    .suggestion-type {
      align-self: center;
      padding: 3px 7px;
      border: 1px solid var(--line);
      border-radius: 999px;
      color: var(--muted);
      font-size: 0.72rem;
      font-weight: 800;
      text-transform: uppercase;
    }
    .time-field {
      position: relative;
    }
    .time-control {
      position: relative;
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 6px;
    }
    .time-picker-button {
      width: auto;
      min-width: 56px;
      padding: 0 12px;
      background: #f5f7f4;
      color: var(--ink);
      border: 1px solid var(--line);
    }
    .time-picker-button:hover {
      background: var(--state-soft);
      color: var(--state);
    }
    .time-picker-panel {
      position: absolute;
      top: calc(100% + 6px);
      left: 0;
      right: 0;
      z-index: 1300;
      display: none;
      gap: 8px;
      padding: 10px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: rgb(255 255 255 / 98%);
      box-shadow: 0 18px 44px rgb(23 33 27 / 16%);
    }
    .time-picker-panel.is-open {
      display: grid;
    }
    .time-select-row {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 88px;
      gap: 8px;
    }
    .time-picker-actions {
      display: flex;
      justify-content: flex-end;
      gap: 8px;
    }
    .time-picker-actions button {
      width: auto;
      min-height: 36px;
      padding: 0 12px;
    }
    input, select, button {
      width: 100%;
      min-height: 44px;
      border-radius: 6px;
      font: inherit;
    }
    input, select {
      border: 1px solid var(--line);
      padding: 0 12px;
      background: #fff;
      color: var(--ink);
    }
    button {
      border: 0;
      padding: 0 16px;
      background: var(--accent);
      color: white;
      font-weight: 750;
      cursor: pointer;
    }
    button:hover { background: var(--accent-dark); }
    button:disabled { opacity: 0.65; cursor: wait; }
    #dashboard {
      display: none;
      margin-top: 22px;
      gap: 16px;
    }
    .top-grid {
      display: grid;
      grid-template-columns: minmax(0, 1.618fr) minmax(320px, 1fr);
      gap: 16px;
    }
    .panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
      box-shadow: 0 1px 0 rgb(23 33 27 / 4%);
    }
    .hero-panel {
      position: relative;
      padding: 22px;
      min-height: 190px;
      display: grid;
      align-content: space-between;
      gap: 18px;
    }
    .decision-row {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      grid-template-areas:
        "copy score"
        "meta meta";
      gap: 14px 18px;
      align-items: start;
    }
    .decision-copy {
      grid-area: copy;
    }
    .decision-meta {
      grid-area: meta;
    }
    .score-ring-wrap {
      grid-area: score;
      display: flex;
      justify-content: flex-end;
    }
    .decision {
      font-size: clamp(2.75rem, 8vw, 6rem);
      line-height: 0.9;
      font-weight: 900;
      color: var(--state);
    }
    .score-ring {
      width: 128px;
      aspect-ratio: 1;
      border-radius: 50%;
      display: grid;
      place-items: center;
      background: conic-gradient(var(--state) var(--score-deg), #e7ebe5 0);
      flex: 0 0 auto;
    }
    .score-ring > span {
      width: 88px;
      aspect-ratio: 1;
      display: grid;
      place-items: center;
      border-radius: 50%;
      background: white;
      font-weight: 850;
      font-size: 1.45rem;
    }
    .hero-meta {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 8px;
      margin-top: 0;
    }
    .meta-card {
      min-height: 58px;
      padding: 10px 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: rgb(255 255 255 / 72%);
      color: var(--muted);
      font-size: 0.76rem;
      font-weight: 800;
      text-transform: uppercase;
      display: grid;
      align-content: center;
      gap: 5px;
    }
    .meta-label {
      color: var(--muted);
      font-size: 0.76rem;
      font-weight: 800;
      text-transform: uppercase;
    }
    .meta-card strong {
      color: var(--ink);
      font-size: clamp(0.95rem, 1.4vw, 1.16rem);
      line-height: 1.1;
      text-transform: none;
      overflow-wrap: anywhere;
    }
    .window-meta {
      margin-top: 0;
    }
    .metric-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 8px;
    }
    .metric {
      min-height: 78px;
      padding: 10px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbfcfa;
      display: grid;
      align-content: center;
      gap: 3px;
      font-variant-numeric: tabular-nums;
    }
    .metric span {
      display: block;
      color: var(--muted);
      font-size: 0.78rem;
      font-weight: 700;
      text-transform: uppercase;
    }
    .metric strong {
      display: block;
      margin-top: 6px;
      font-size: clamp(1.05rem, 1.7vw, 1.45rem);
      line-height: 1;
    }
    .panel-title {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 14px 18px;
      border-bottom: 1px solid var(--line);
      background: #fcfdfa;
    }
    .panel-title small {
      color: var(--muted);
      font-weight: 650;
    }
    .panel-body {
      padding: 18px;
    }
    .conditions-panel {
      margin-top: 16px;
    }
    .action-primary {
      margin: 0 0 14px;
      padding: 12px 14px;
      border-radius: 8px;
      background: var(--state-soft);
      color: var(--state);
      font-weight: 800;
    }
    .action-grid {
      display: grid;
      gap: 14px;
    }
    .action-block {
      padding-top: 2px;
    }
    .action-block h3 {
      margin: 0 0 7px;
      font-size: 0.92rem;
      color: var(--ink);
    }
    .action-block ul,
    #risks {
      list-style: none;
      padding-left: 0;
    }
    .action-block li,
    #risks li {
      position: relative;
      padding-left: 22px;
    }
    .action-block li::before {
      content: "";
      position: absolute;
      left: 0;
      top: 0.38em;
      width: 12px;
      height: 12px;
      border: 2px solid var(--state);
      border-radius: 4px;
      background: white;
    }
    .action-block li::after {
      content: "";
      position: absolute;
      left: 4px;
      top: 0.48em;
      width: 4px;
      height: 8px;
      border: solid var(--state);
      border-width: 0 2px 2px 0;
      transform: rotate(45deg);
    }
    #risks li::before {
      content: "";
      position: absolute;
      left: 0;
      top: 0.62em;
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--state);
    }
    .bars {
      display: grid;
      gap: 12px;
    }
    .bar-row {
      display: grid;
      grid-template-columns: 140px minmax(0, 1fr) 46px;
      gap: 10px;
      align-items: center;
      color: var(--muted);
      font-size: 0.9rem;
      font-weight: 650;
    }
    .track {
      height: 10px;
      border-radius: 999px;
      background: #e8ece6;
      overflow: hidden;
    }
    .fill {
      height: 100%;
      width: var(--value);
      border-radius: inherit;
      background: var(--state);
    }
    .weather-strip {
      display: grid;
      grid-template-columns: repeat(7, minmax(0, 1fr));
      gap: 8px;
    }
    .weather-cell {
      min-height: 78px;
      padding: 10px;
      border-radius: 8px;
      background: #f5f7f4;
      border: 1px solid var(--line);
      display: grid;
      align-content: center;
      gap: 3px;
      font-variant-numeric: tabular-nums;
    }
    .trend-trigger {
      cursor: crosshair;
      transition: border-color 140ms ease, box-shadow 140ms ease, transform 140ms ease;
    }
    .trend-trigger:hover,
    .trend-trigger.is-active {
      border-color: var(--state);
      box-shadow: 0 8px 22px rgb(31 122 77 / 12%);
      transform: translateY(-1px);
    }
    .trend-trigger.is-locked {
      border-color: var(--state);
      background: var(--state-soft);
    }
    .weather-cell span {
      color: var(--muted);
      font-size: 0.78rem;
      font-weight: 700;
    }
    .weather-cell strong {
      font-size: clamp(0.95rem, 1.3vw, 1.08rem);
      line-height: 1.1;
      overflow-wrap: anywhere;
    }
    .timeline-panel {
      margin-top: 16px;
    }
    .analysis-grid .timeline-panel {
      margin-top: 0;
    }
    .chart-wrap {
      position: relative;
      height: 280px;
      overflow: hidden;
    }
    #timelineChart {
      width: 100%;
      height: 100%;
      display: block;
    }
    .chart-tooltip {
      position: absolute;
      min-width: 168px;
      pointer-events: none;
      display: none;
      padding: 10px 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: rgb(255 255 255 / 96%);
      box-shadow: 0 10px 24px rgb(0 0 0 / 14%);
      color: var(--ink);
      font-size: 0.85rem;
      z-index: 2;
    }
    .chart-tooltip strong {
      display: block;
      margin-bottom: 6px;
      font-size: 0.9rem;
    }
    .chart-tooltip span {
      display: flex;
      justify-content: space-between;
      gap: 18px;
      color: var(--muted);
      font-weight: 650;
    }
    .trend-popover {
      position: fixed;
      z-index: 1200;
      width: min(560px, calc(100vw - 32px));
      display: none;
      box-shadow: 0 22px 60px rgb(23 33 27 / 18%);
    }
    .trend-popover.is-open {
      display: block;
    }
    .trend-popover .panel-title {
      padding: 12px 14px;
    }
    .trend-popover .panel-title h2 {
      font-size: 1rem;
    }
    .trend-popover .chart-wrap {
      height: 230px;
      padding: 12px;
    }
    .chart-legend {
      display: flex;
      flex-wrap: wrap;
      gap: 14px;
      color: var(--muted);
      font-size: 0.85rem;
      font-weight: 700;
    }
    .legend-line {
      display: inline-block;
      width: 22px;
      height: 3px;
      border-radius: 999px;
      margin-right: 6px;
      vertical-align: middle;
      background: var(--color);
    }
    .legend-bar {
      display: inline-block;
      width: 14px;
      height: 10px;
      border-radius: 2px;
      margin-right: 6px;
      vertical-align: middle;
      background: var(--blue);
      opacity: 0.75;
    }
    .lower-grid {
      display: grid;
      grid-template-columns: minmax(360px, 0.95fr) minmax(420px, 1.05fr);
      gap: 16px;
      margin-top: 16px;
    }
    .analysis-grid {
      display: grid;
      grid-template-columns: minmax(0, 1fr);
      gap: 16px;
      margin-top: 16px;
    }
    ul {
      margin: 0;
      padding-left: 20px;
    }
    li + li { margin-top: 8px; }
    #map {
      height: 430px;
      width: 100%;
      background: #e8ece6;
    }
    .fallback-map {
      position: relative;
      height: 430px;
      width: 100%;
      overflow: hidden;
      background:
        linear-gradient(90deg, rgb(255 255 255 / 45%) 1px, transparent 1px),
        linear-gradient(rgb(255 255 255 / 45%) 1px, transparent 1px),
        #dfe8e1;
      background-size: 56px 56px;
    }
    .fallback-map::before {
      content: "Seattle Area";
      position: absolute;
      top: 14px;
      left: 16px;
      color: var(--muted);
      font-weight: 800;
      letter-spacing: 0;
    }
    .bubble {
      position: absolute;
      width: var(--size);
      height: var(--size);
      transform: translate(-50%, -50%);
      border-radius: 50%;
      background: var(--color);
      opacity: 0.78;
      border: 2px solid white;
      box-shadow: 0 4px 14px rgb(0 0 0 / 18%);
      display: grid;
      place-items: center;
      color: white;
      font-size: 0.72rem;
      font-weight: 850;
      padding: 0;
      min-height: 0;
    }
    .drop-pin {
      width: 28px;
      height: 28px;
      border-radius: 50% 50% 50% 0;
      background: #17211b;
      border: 3px solid white;
      box-shadow: 0 6px 16px rgb(0 0 0 / 25%);
      transform: rotate(-45deg);
    }
    .drop-pin::after {
      content: "";
      position: absolute;
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: white;
      top: 7px;
      left: 7px;
    }
    .fallback-pin {
      position: absolute;
      left: var(--x);
      top: var(--y);
      width: 28px;
      height: 28px;
      border: 3px solid white;
      border-radius: 50% 50% 50% 0;
      background: #17211b;
      box-shadow: 0 6px 16px rgb(0 0 0 / 25%);
      transform: translate(-50%, -100%) rotate(-45deg);
      z-index: 3;
    }
    .fallback-pin::after {
      content: "";
      position: absolute;
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: white;
      top: 7px;
      left: 7px;
    }
    .map-list {
      display: grid;
      gap: 8px;
      max-height: 190px;
      overflow: auto;
      margin-top: 12px;
      padding-right: 4px;
    }
    .map-item {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 10px;
      padding: 10px 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbfcfa;
      font-weight: 700;
    }
    .map-item small {
      display: block;
      color: var(--muted);
      font-weight: 600;
    }
    .legend {
      display: flex;
      gap: 12px;
      align-items: center;
      flex-wrap: wrap;
      color: var(--muted);
      font-size: 0.85rem;
      font-weight: 650;
    }
    .dot {
      display: inline-block;
      width: 10px;
      height: 10px;
      border-radius: 50%;
      margin-right: 5px;
    }
    .error {
      margin-top: 16px;
      display: none;
      color: var(--red);
      font-weight: 650;
    }
    .muted { color: var(--muted); }
    .leaflet-popup-content { font: 13px/1.4 system-ui, sans-serif; }
    @media (max-width: 900px) {
      header, .top-grid, .lower-grid, .analysis-grid { grid-template-columns: 1fr; display: grid; }
      .header-actions { justify-content: flex-start; }
      form { grid-template-columns: 1fr 1fr; }
      .metric-grid, .weather-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .hero-meta { grid-template-columns: 1fr; }
      .bar-row { grid-template-columns: 110px minmax(0, 1fr) 40px; }
    }
    @media (max-width: 560px) {
      main { width: min(100% - 24px, 1180px); padding-top: 24px; }
      form, .metric-grid, .weather-strip { grid-template-columns: 1fr; }
      .decision-row {
        grid-template-columns: 1fr;
        grid-template-areas:
          "copy"
          "score"
          "meta";
      }
      .score-ring-wrap { justify-content: flex-start; }
      #map { height: 360px; }
    }
  </style>
  <script>
    window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };
  </script>
  <script defer src="/_vercel/insights/script.js"></script>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Plan With Weather</h1>
        <p>Plan your next outdoor window with weather-aware guidance, nearby options, and clear go/no-go recommendations.</p>
      </div>
      <nav class="header-actions" aria-label="Feedback">
        <div class="language-menu">
          <button class="language-button" type="button" aria-haspopup="true">English</button>
          <div class="language-list" role="menu">
            <a class="is-active" href="/" role="menuitem">English</a>
            <a href="/zh" role="menuitem">中文</a>
          </div>
        </div>
        <a class="feedback-link" href="/feedback">Feedback</a>
      </nav>
    </header>

    <form id="planner">
      <label class="location-field">
        Where are you going?
        <input name="location" placeholder="Search a trail, park, course, or address" autocomplete="off" aria-autocomplete="list" aria-controls="destinationSuggestions" />
        <div id="destinationSuggestions" class="suggestion-dropdown" role="listbox"></div>
      </label>
      <label>
        What activity?
        <select name="activity">
          <option value="golf">Golf</option>
          <option value="hiking">Hiking</option>
          <option value="tennis">Tennis</option>
        </select>
      </label>
      <label class="time-field">
        What time?
        <div class="time-control">
          <input name="time" autocomplete="off" />
          <button id="timePickerButton" class="time-picker-button" type="button">Pick</button>
          <div id="timePickerPanel" class="time-picker-panel" aria-hidden="true">
            <input id="timeDatePicker" type="date" />
            <div class="time-select-row">
              <select id="timeHourPicker" aria-label="Hour"></select>
              <select id="timeMinutePicker" aria-label="Minute">
                <option value="00">00</option>
                <option value="30">30</option>
              </select>
            </div>
            <div class="time-picker-actions">
              <button id="timePickerCancel" class="time-picker-button" type="button">Cancel</button>
              <button id="timePickerApply" type="button">Apply</button>
            </div>
          </div>
        </div>
      </label>
      <label>
        Hours
        <input name="window_hours" type="number" min="1" max="12" value="4" />
      </label>
      <button type="submit">Check</button>
    </form>
    <div id="error" class="error"></div>

    <section id="dashboard" aria-live="polite">
      <div class="top-grid">
        <article class="panel hero-panel">
          <div class="decision-row">
            <div class="decision-copy">
              <div id="decision" class="decision"></div>
              <p id="summary"></p>
            </div>
            <div class="score-ring-wrap">
              <div id="scoreRing" class="score-ring" style="--score-deg: 0deg;"><span id="score">0</span></div>
            </div>
            <div class="hero-meta decision-meta">
              <div class="meta-card"><span class="meta-label">Location</span><strong id="heroLocation">--</strong></div>
              <div class="meta-card"><span class="meta-label">Start</span><strong id="selectedTime">--</strong></div>
              <div class="meta-card window-meta"><span class="meta-label">Window</span><strong id="bestWindow">--</strong></div>
            </div>
          </div>
        </article>

        <article class="panel">
          <div class="panel-title">
            <h2>Score Drivers</h2>
            <small id="componentLabel">Activity model</small>
          </div>
          <div class="panel-body">
            <div id="componentBars" class="bars"></div>
          </div>
        </article>
      </div>

      <article class="panel conditions-panel">
        <div class="panel-title">
          <h2>Current Conditions</h2>
          <small>Hover a metric to isolate the trend</small>
        </div>
        <div class="panel-body">
          <div class="weather-strip">
            <div class="weather-cell trend-trigger" data-trend="temperature" tabindex="0"><span>Temperature</span><strong id="metricTemp">--</strong></div>
            <div class="weather-cell trend-trigger" data-trend="rain" tabindex="0"><span>Rain</span><strong id="metricRain">--</strong></div>
            <div class="weather-cell trend-trigger" data-trend="wind" tabindex="0"><span>Wind</span><strong id="metricWind">--</strong></div>
            <div class="weather-cell trend-trigger" data-trend="gusts" tabindex="0"><span>Gusts</span><strong id="metricGusts">--</strong></div>
            <div class="weather-cell"><span>Visibility</span><strong id="metricVisibility">--</strong></div>
            <div class="weather-cell"><span>Cloud</span><strong id="metricCloud">--</strong></div>
            <div class="weather-cell trend-trigger" data-trend="uv" tabindex="0"><span>UV Index</span><strong id="metricUv">--</strong></div>
          </div>
        </div>
      </article>

      <div class="lower-grid">
        <article class="panel">
          <div class="panel-title">
            <h2>Action Plan</h2>
          </div>
          <div class="panel-body">
            <p id="actionPrimary" class="action-primary"></p>
            <h3 style="font-size: 1rem;">Summary</h3>
            <p id="recommendation"></p>
            <div class="action-grid">
              <div class="action-block">
                <h3>Timing</h3>
                <ul id="actionTiming"></ul>
              </div>
              <div class="action-block">
                <h3>Gear</h3>
                <ul id="actionGear"></ul>
              </div>
              <div class="action-block">
                <h3>Risk Handling</h3>
                <ul id="actionRisk"></ul>
              </div>
            </div>
            <h3 style="margin-top: 18px; font-size: 1rem;">Risks</h3>
            <ul id="risks" style="margin-top: 8px;"></ul>
          </div>
        </article>

        <article class="panel">
          <div class="panel-title">
            <div>
              <h2>Location Heatmap</h2>
              <small id="heatmapSummary">Scores for curated MVP locations</small>
            </div>
            <div class="legend">
              <span><i class="dot" style="background:#1f7a4d"></i>GO</span>
              <span><i class="dot" style="background:#bc7a00"></i>NOT IDEAL</span>
              <span><i class="dot" style="background:#a12828"></i>AVOID</span>
            </div>
          </div>
          <div id="map"></div>
          <div class="panel-body">
            <div id="mapList" class="map-list"></div>
          </div>
        </article>
      </div>
    </section>

    <div id="trendPopover" class="panel trend-popover" role="dialog" aria-hidden="true">
      <div class="panel-title">
        <div>
          <h2 id="trendPopoverTitle">Window Trend</h2>
          <small id="timelineSummary">Hover a metric card to preview its trend</small>
        </div>
      </div>
      <div class="panel-body chart-wrap">
        <canvas id="timelineChart" width="1000" height="230"></canvas>
        <div id="timelineTooltip" class="chart-tooltip"></div>
      </div>
    </div>

  </main>

  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const LANGUAGE = "en";
    const form = document.querySelector("#planner");
    const button = form.querySelector("button");
    const dashboard = document.querySelector("#dashboard");
    const error = document.querySelector("#error");
    let map;
    let markerLayer;
    let pinLayer;
    let timelineState = null;
    let timelinePoints = [];
    let activeTrendMetric = null;
    let timelineSummaryText = "Hover a metric card to isolate that trend";
    let requestSeq = 0;
    let destinationSuggestTimer = null;
    let destinationSuggestSeq = 0;
    let activeSuggestionIndex = -1;
    let currentSuggestions = [];
    let suppressNextTimePicker = false;
    const locationInput = form.elements.location;
    const timeInput = form.elements.time;
    const timePickerPanel = document.querySelector("#timePickerPanel");
    const timeDatePicker = document.querySelector("#timeDatePicker");
    const timeHourPicker = document.querySelector("#timeHourPicker");
    const timeMinutePicker = document.querySelector("#timeMinutePicker");
    const timePickerButton = document.querySelector("#timePickerButton");
    const timePickerApply = document.querySelector("#timePickerApply");
    const timePickerCancel = document.querySelector("#timePickerCancel");
    const destinationSuggestions = document.querySelector("#destinationSuggestions");

    const initialPlannerTime = defaultPlannerTime();
    timeInput.value = formatDefaultTime(initialPlannerTime);
    populateHourOptions();
    setPickerControls(initialPlannerTime);

    timeInput.addEventListener("focus", () => {
      if (suppressNextTimePicker) {
        suppressNextTimePicker = false;
        return;
      }
      showTimePicker();
    });
    timePickerButton.addEventListener("click", () => showTimePicker());
    timePickerApply.addEventListener("click", () => applyTimePicker());
    timePickerCancel.addEventListener("click", () => hideTimePicker());
    document.addEventListener("click", (event) => {
      if (!event.target.closest(".time-field")) {
        hideTimePicker();
      }
    });

    function applyTimePicker() {
      const selected = parsePickerTime(timeDatePicker.value, timeHourPicker.value, timeMinutePicker.value);
      if (selected) {
        timeInput.value = formatDefaultTime(selected);
      }
      hideTimePicker();
      suppressNextTimePicker = true;
      timeInput.focus();
    }

    locationInput.addEventListener("focus", () => {
      queueDestinationSuggestions(0);
    });

    locationInput.addEventListener("click", () => {
      queueDestinationSuggestions(0);
    });

    locationInput.addEventListener("input", () => {
      queueDestinationSuggestions(120);
    });

    locationInput.addEventListener("change", () => {
      queueDestinationSuggestions(0);
    });

    locationInput.addEventListener("compositionend", () => {
      queueDestinationSuggestions(0);
    });

    locationInput.addEventListener("keyup", (event) => {
      if (["ArrowDown", "ArrowUp", "Enter", "Escape"].includes(event.key)) return;
      queueDestinationSuggestions(80);
    });

    locationInput.addEventListener("keydown", (event) => {
      if (!destinationSuggestions.classList.contains("is-open") || !currentSuggestions.length) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setActiveSuggestion(Math.min(currentSuggestions.length - 1, activeSuggestionIndex + 1));
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        setActiveSuggestion(Math.max(0, activeSuggestionIndex - 1));
      } else if (event.key === "Enter" && activeSuggestionIndex >= 0) {
        event.preventDefault();
        selectDestinationSuggestion(currentSuggestions[activeSuggestionIndex]);
      } else if (event.key === "Escape") {
        hideDestinationSuggestions();
      }
    });

    document.addEventListener("click", (event) => {
      if (!event.target.closest(".location-field")) {
        hideDestinationSuggestions();
      }
    });

    function queueDestinationSuggestions(delay = 120) {
      loadDestinationSuggestions(locationInput.value.trim(), delay);
    }

    async function loadDestinationSuggestions(query, delay = 0) {
      window.clearTimeout(destinationSuggestTimer);
      const requestId = ++destinationSuggestSeq;
      const normalized = query.trim();
      if (!normalized) {
        renderDestinationSuggestions([]);
        return;
      }
      const request = async () => {
        try {
          const activity = encodeURIComponent(form.elements.activity.value || "");
          const response = await fetch(`/api/destinations/suggest?q=${encodeURIComponent(normalized)}&limit=8&activity=${activity}`);
          if (!response.ok) return;
          const payload = await response.json();
          if (requestId !== destinationSuggestSeq) return;
          renderDestinationSuggestions(payload.suggestions || []);
        } catch (err) {
          if (requestId !== destinationSuggestSeq) return;
          renderDestinationSuggestions([]);
        }
      };
      if (delay > 0) {
        destinationSuggestTimer = window.setTimeout(request, delay);
      } else {
        await request();
      }
    }

    function renderDestinationSuggestions(items) {
      currentSuggestions = items;
      activeSuggestionIndex = -1;
      destinationSuggestions.replaceChildren();
      if (!items.length) {
        hideDestinationSuggestions();
        return;
      }
      items.forEach((item, index) => {
        const option = document.createElement("button");
        option.type = "button";
        option.className = "suggestion-option";
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        option.innerHTML = `
          <span>
            <strong>${escapeHtml(item.destination)}</strong>
            <span>${escapeHtml([item.city, item.state].filter(Boolean).join(", ") || "Saved destination")}</span>
          </span>
          <em class="suggestion-type">${escapeHtml(item.place_type || "place")}</em>
        `;
        option.addEventListener("mousedown", (event) => {
          event.preventDefault();
          selectDestinationSuggestion(item);
        });
        option.addEventListener("mouseenter", () => setActiveSuggestion(index));
        destinationSuggestions.appendChild(option);
      });
      destinationSuggestions.classList.add("is-open");
    }

    function setActiveSuggestion(index) {
      activeSuggestionIndex = index;
      [...destinationSuggestions.querySelectorAll(".suggestion-option")].forEach((option, optionIndex) => {
        const active = optionIndex === index;
        option.classList.toggle("is-active", active);
        option.setAttribute("aria-selected", active ? "true" : "false");
      });
    }

    function selectDestinationSuggestion(item) {
      locationInput.value = item.destination;
      syncActivityFromSuggestion(item);
      hideDestinationSuggestions();
      locationInput.focus();
    }

    function syncActivityFromSuggestion(item) {
      const placeType = String(item.place_type || "").toLowerCase();
      const activitySelect = form.elements.activity;
      const hasMatchingActivity = [...activitySelect.options].some((option) => option.value === placeType);
      if (hasMatchingActivity && activitySelect.value !== placeType) {
        activitySelect.value = placeType;
        activitySelect.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }

    function hideDestinationSuggestions() {
      activeSuggestionIndex = -1;
      destinationSuggestions.classList.remove("is-open");
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideDestinationSuggestions();
      const requestId = ++requestSeq;
      error.style.display = "none";
      dashboard.style.display = "grid";
      resetDashboardLoading();
      button.disabled = true;
      button.textContent = "Checking";

      const data = Object.fromEntries(new FormData(form).entries());
      data.window_hours = Number(data.window_hours || 4);
      data.language = LANGUAGE;

      const nearbyPromise = fetchJson("/api/nearby-locations", { location: data.location, activity: data.activity, limit: 12 })
        .then((payload) => ({ payload }))
        .catch((err) => ({ err }));
      const heatmapPromise = fetchJson("/heatmap", { location: data.location, activity: data.activity, time: data.time, window_hours: data.window_hours })
        .then((payload) => ({ payload }))
        .catch((err) => ({ err }));
      try {
        const planResponse = await fetchJson("/plan", data);
        if (requestId !== requestSeq) return;
        renderPlan(planResponse);
        timelinePoints = planResponse.timeline || [];
        timelineState = null;
        hideTrendPopover();
        setTimeout(() => {
          map && map.invalidateSize();
        }, 50);
        renderHeatmapShell(planResponse.location, data.activity);
        button.disabled = false;
        button.textContent = "Check";

        try {
          const nearbyResult = await nearbyPromise;
          if (requestId !== requestSeq) return;
          if (!nearbyResult.err) {
            renderNearbyHeatmap(nearbyResult.payload, planResponse.location);
          }
        } catch (nearbyErr) {
          if (requestId !== requestSeq) return;
        }

        try {
          const heatmapResult = await heatmapPromise;
          if (requestId !== requestSeq) return;
          if (heatmapResult.err) throw heatmapResult.err;
          renderHeatmap(heatmapResult.payload, planResponse.location);
        } catch (heatmapErr) {
          if (requestId !== requestSeq) return;
          renderHeatmapError(heatmapErr);
        }
      } catch (err) {
        if (requestId !== requestSeq) return;
        error.textContent = err.message;
        error.style.display = "block";
        dashboard.style.display = "none";
      } finally {
        if (requestId === requestSeq) {
          button.disabled = false;
          button.textContent = "Check";
        }
      }
    });

    async function fetchJson(url, data) {
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.detail || "Request failed.");
      }
      return payload;
    }

    function resetDashboardLoading() {
      applyDecisionTheme("GO");
      document.querySelector("#decision").textContent = "Checking";
      document.querySelector("#score").textContent = "0";
      document.querySelector("#scoreRing").style.setProperty("--score-deg", "0deg");
      document.querySelector("#summary").textContent = "Fetching forecast and evaluating conditions";
      document.querySelector("#heroLocation").textContent = form.elements.location.value || "--";
      document.querySelector("#selectedTime").textContent = form.elements.time.value || "--";
      document.querySelector("#bestWindow").textContent = "--";
      document.querySelector("#componentLabel").textContent = "Scoring";
      ["#metricTemp", "#metricRain", "#metricWind", "#metricGusts", "#metricVisibility", "#metricCloud", "#metricUv"].forEach((selector) => {
        document.querySelector(selector).textContent = "--";
      });
      document.querySelector("#componentBars").innerHTML = `<div class="map-item"><span>Loading score drivers<small>Forecast request in progress</small></span></div>`;
      document.querySelector("#actionPrimary").textContent = "Building action plan...";
      fillList("#actionTiming", ["Loading timing guidance."]);
      fillList("#actionGear", ["Loading gear guidance."]);
      fillList("#actionRisk", ["Loading risk handling."]);
      document.querySelector("#recommendation").textContent = "Loading summary...";
      fillList("#risks", ["Loading risks."]);
      renderHeatmapLoading();
      timelinePoints = [];
      timelineState = null;
      hideTrendPopover();
    }

    function renderPlan(payload) {
      const weather = payload.weather;
      const score = Number(payload.score || 0);
      applyDecisionTheme(payload.decision);
      document.querySelector("#decision").textContent = payload.decision_label || payload.decision;
      document.querySelector("#score").textContent = `${score}`;
      document.querySelector("#scoreRing").style.setProperty("--score-deg", `${score * 3.6}deg`);
      document.querySelector("#summary").textContent = LANGUAGE === "zh"
        ? `${payload.activity_label || activityName(payload.activity)}活动适合度`
        : `${payload.activity} readiness for the selected window`;
      document.querySelector("#heroLocation").textContent = payload.location.name;
      document.querySelector("#recommendation").textContent = payload.recommendation;
      document.querySelector("#metricTemp").textContent = `${fmt(weather.temperature_c, 1)} C`;
      document.querySelector("#metricRain").textContent = `${fmt(weather.precipitation_mm, 2)} mm/h`;
      document.querySelector("#metricWind").textContent = `${fmt(weather.wind_speed_kmh, 1)} km/h`;
      document.querySelector("#metricGusts").textContent = `${fmt(weather.wind_gust_kmh, 1)} km/h`;
      document.querySelector("#metricVisibility").textContent = weather.visibility_m === null || weather.visibility_m === undefined ? "--" : `${fmt(Number(weather.visibility_m) / 1000, 1)} km`;
      document.querySelector("#metricCloud").textContent = `${fmt(weather.cloud_cover_pct, 0)}%`;
      document.querySelector("#metricUv").textContent = weather.uv_index === null || weather.uv_index === undefined ? "--" : fmt(weather.uv_index, 1);
      document.querySelector("#selectedTime").textContent = shortTime(payload.selected_time);
      document.querySelector("#bestWindow").textContent = payload.best_window;
      document.querySelector("#componentLabel").textContent = LANGUAGE === "zh"
        ? `${payload.activity_label || activityName(payload.activity)}评分`
        : `${payload.activity} scoring`;
      timelineSummaryText = `${payload.timeline.length} hourly points during ${payload.best_window}`;
      document.querySelector("#timelineSummary").textContent = timelineSummaryText;
      renderActionPlan(payload.action_plan);

      const risks = document.querySelector("#risks");
      risks.replaceChildren();
      const riskItems = payload.risks.length ? payload.risks : ["No major weather risks detected in this window."];
      riskItems.forEach((risk) => {
        const item = document.createElement("li");
        item.textContent = risk;
        risks.appendChild(item);
      });

      const bars = document.querySelector("#componentBars");
      bars.replaceChildren();
      Object.entries(payload.component_scores).forEach(([name, value]) => {
        const pct = Math.round(Number(value) * 100);
        const row = document.createElement("div");
        row.className = "bar-row";
        row.innerHTML = `
          <span>${payload.component_labels?.[name] || labelize(name)}</span>
          <div class="track"><div class="fill" style="--value:${pct}%; background:${scoreColor(pct)}"></div></div>
          <span>${pct}</span>
        `;
        bars.appendChild(row);
      });
    }

    function renderActionPlan(plan) {
      const fallback = {
        primary_action: "Review the recommendation before leaving",
        timing: [],
        gear: [],
        risk_mitigation: [],
      };
      const actionPlan = plan || fallback;
      document.querySelector("#actionPrimary").textContent = actionPlan.primary_action || fallback.primary_action;
      fillList("#actionTiming", actionPlan.timing);
      fillList("#actionGear", actionPlan.gear);
      fillList("#actionRisk", actionPlan.risk_mitigation);
    }

    function fillList(selector, items) {
      const list = document.querySelector(selector);
      list.replaceChildren();
      const values = items && items.length ? items : ["No special action needed."];
      values.forEach((value) => {
        const item = document.createElement("li");
        item.textContent = value;
        list.appendChild(item);
      });
    }

    const trendLabels = {
      temperature: "Temperature",
      rain: "Rain",
      wind: "Wind",
      gusts: "Gusts",
      uv: "UV Index",
    };
    document.querySelectorAll(".trend-trigger").forEach((card) => {
      card.addEventListener("mouseenter", () => showTrendPopover(card));
      card.addEventListener("focus", () => showTrendPopover(card));
      card.addEventListener("mouseleave", hideTrendPopover);
      card.addEventListener("blur", hideTrendPopover);
    });

    function showTrendPopover(card) {
      const metric = card.dataset.trend;
      const popover = document.querySelector("#trendPopover");
      popover.classList.add("is-open");
      popover.setAttribute("aria-hidden", "false");
      positionTrendPopover(card, popover);
      document.querySelector("#trendPopoverTitle").textContent = `${trendLabels[metric]} Trend`;
      setActiveTrend(metric);
    }

    function hideTrendPopover() {
      activeTrendMetric = null;
      timelineState = null;
      document.querySelectorAll(".trend-trigger").forEach((card) => {
        card.classList.remove("is-active");
      });
      const popover = document.querySelector("#trendPopover");
      popover.classList.remove("is-open");
      popover.setAttribute("aria-hidden", "true");
      document.querySelector("#timelineTooltip").style.display = "none";
    }

    function positionTrendPopover(card, popover) {
      const rect = card.getBoundingClientRect();
      const width = Math.min(560, window.innerWidth - 32);
      const height = 330;
      const preferredLeft = rect.left + rect.width / 2 - width / 2;
      const left = Math.min(Math.max(16, preferredLeft), window.innerWidth - width - 16);
      const below = rect.bottom + 12;
      const above = rect.top - height - 12;
      const top = below + height < window.innerHeight ? below : Math.max(16, above);
      popover.style.left = `${left}px`;
      popover.style.top = `${top}px`;
    }

    function setActiveTrend(metric) {
      activeTrendMetric = metric;
      document.querySelectorAll(".trend-trigger").forEach((card) => {
        card.classList.toggle("is-active", Boolean(metric) && card.dataset.trend === metric);
      });
      const summary = document.querySelector("#timelineSummary");
      if (metric) {
        summary.textContent = `${timelineSummaryText}.`;
      } else {
        summary.textContent = timelineSummaryText;
      }
      renderTimeline(timelinePoints, null, activeTrendMetric);
    }

    function applyDecisionTheme(decision) {
      const root = document.documentElement;
      const themes = {
        GO: ["#1f7a4d", "#edf6f1"],
        "NOT IDEAL": ["#bc7a00", "#fff6e5"],
        AVOID: ["#a12828", "#fff0f0"],
      };
      const [color, soft] = themes[decision] || themes.GO;
      root.style.setProperty("--state", color);
      root.style.setProperty("--state-soft", soft);
    }

    function renderTimeline(points, hoverIndex = null, activeMetric = null) {
      const canvas = document.querySelector("#timelineChart");
      const ctx = canvas.getContext("2d");
      const rect = canvas.getBoundingClientRect();
      const scale = window.devicePixelRatio || 1;
      const cssWidth = rect.width || canvas.parentElement.clientWidth || 1000;
      const cssHeight = rect.height || 280;
      canvas.width = Math.floor(Math.max(720, cssWidth) * scale);
      canvas.height = Math.floor(cssHeight * scale);
      ctx.setTransform(scale, 0, 0, scale, 0, 0);

      const width = canvas.width / scale;
      const height = canvas.height / scale;
      ctx.clearRect(0, 0, width, height);

      if (!points.length) {
        timelineState = null;
        ctx.fillStyle = "#657069";
        ctx.font = "14px system-ui, sans-serif";
        ctx.fillText("No hourly timeline available for this range.", 18, 32);
        return;
      }

      const pad = { top: 18, right: 54, bottom: 42, left: 46 };
      const plotW = width - pad.left - pad.right;
      const plotH = height - pad.top - pad.bottom;
      const temps = points.map((p) => Number(p.temperature_c || 0));
      const winds = points.map((p) => Number(p.wind_speed_kmh || 0));
      const gusts = points.map((p) => Number(p.wind_gust_kmh || 0));
      const uvs = points.map((p) => Number(p.uv_index || 0));
      const rains = points.map((p) => Number(p.precipitation_mm || 0));
      const scaledUvs = uvs.map((value) => value * 4);
      const rainMax = Math.max(...rains, 0.2);
      let leftMin = Math.floor(Math.min(...temps, ...winds, ...gusts, ...scaledUvs, 0) / 5) * 5;
      let leftMax = Math.ceil(Math.max(...temps, ...winds, ...gusts, ...scaledUvs, 5) / 5) * 5;

      if (activeMetric) {
        const axis = metricAxis(activeMetric, { temps, winds, gusts, uvs, rains });
        leftMin = axis.min;
        leftMax = axis.max;
      }
      timelineState = { points, pad, plotW, plotH, leftMin, leftMax, rainMax, width, height, activeMetric };

      drawGrid(ctx, pad, plotW, plotH, leftMin, leftMax, width);
      if (!activeMetric) {
        drawRainBars(ctx, points, rains, rainMax, pad, plotW, plotH, 0.45);
      } else if (activeMetric === "rain") {
        drawRainBars(ctx, points, rains, leftMax, pad, plotW, plotH, 0.88);
      }
      if (!activeMetric || activeMetric === "temperature") {
        drawLine(ctx, points, temps, "#a12828", pad, plotW, plotH, leftMin, leftMax);
      }
      if (!activeMetric || activeMetric === "wind") {
        drawLine(ctx, points, winds, "#1f7a4d", pad, plotW, plotH, leftMin, leftMax);
      }
      if (!activeMetric || activeMetric === "gusts") {
        drawLine(ctx, points, gusts, "#bc7a00", pad, plotW, plotH, leftMin, leftMax);
      }
      if (!activeMetric) {
        drawLine(ctx, points, scaledUvs, "#6d5bd0", pad, plotW, plotH, leftMin, leftMax);
      } else if (activeMetric === "uv") {
        drawLine(ctx, points, uvs, "#6d5bd0", pad, plotW, plotH, leftMin, leftMax);
      }
      drawXAxis(ctx, points, pad, plotW, height);
      if (hoverIndex !== null) {
        drawHover(ctx, timelineState, hoverIndex);
      }
    }

    function metricAxis(metric, values) {
      const series = {
        temperature: values.temps,
        rain: values.rains,
        wind: values.winds,
        gusts: values.gusts,
        uv: values.uvs,
      }[metric] || [];
      const maxValue = series.length ? Math.max(...series) : 0;
      const minValue = series.length ? Math.min(...series) : 0;
      if (metric === "temperature") {
        return {
          min: Math.floor(minValue - 1),
          max: Math.ceil(maxValue + 1),
        };
      }
      if (metric === "uv") {
        return {
          min: 0,
          max: Math.max(2, Math.ceil(maxValue + 0.5)),
        };
      }
      if (metric === "rain") {
        return {
          min: 0,
          max: Math.max(0.2, Math.ceil((maxValue + 0.05) * 10) / 10),
        };
      }
      return {
        min: 0,
        max: Math.max(5, Math.ceil((maxValue + 1) / 5) * 5),
      };
    }

    function drawGrid(ctx, pad, plotW, plotH, min, max, width) {
      ctx.strokeStyle = "#d9ded7";
      ctx.lineWidth = 1;
      ctx.fillStyle = "#657069";
      ctx.font = "12px system-ui, sans-serif";
      for (let i = 0; i <= 4; i++) {
        const y = pad.top + (plotH * i) / 4;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(width - pad.right, y);
        ctx.stroke();
        const value = max - ((max - min) * i) / 4;
        ctx.fillText(formatAxisValue(value), 10, y + 4);
      }
    }

    function formatAxisValue(value) {
      return Math.abs(value) < 10 && value % 1 !== 0 ? value.toFixed(1) : String(Math.round(value));
    }

    function drawRainBars(ctx, points, values, max, pad, plotW, plotH, heightRatio = 0.45) {
      const barW = Math.max(8, plotW / Math.max(points.length, 1) * 0.42);
      ctx.fillStyle = "rgba(40, 105, 143, 0.62)";
      values.forEach((value, index) => {
        const x = xFor(index, points.length, pad, plotW) - barW / 2;
        const h = (value / max) * (plotH * heightRatio);
        ctx.fillRect(x, pad.top + plotH - h, barW, h);
      });
    }

    function drawLine(ctx, points, values, color, pad, plotW, plotH, min, max) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      values.forEach((value, index) => {
        const x = xFor(index, points.length, pad, plotW);
        const y = pad.top + plotH - ((value - min) / Math.max(1, max - min)) * plotH;
        if (index === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.fillStyle = color;
      values.forEach((value, index) => {
        const x = xFor(index, points.length, pad, plotW);
        const y = pad.top + plotH - ((value - min) / Math.max(1, max - min)) * plotH;
        ctx.beginPath();
        ctx.arc(x, y, 3.5, 0, Math.PI * 2);
        ctx.fill();
      });
    }

    function drawXAxis(ctx, points, pad, plotW, height) {
      ctx.fillStyle = "#657069";
      ctx.font = "12px system-ui, sans-serif";
      points.forEach((point, index) => {
        const x = xFor(index, points.length, pad, plotW);
        const label = new Date(point.time).toLocaleTimeString([], { hour: "numeric" });
        ctx.fillText(label, x - 12, height - 15);
      });
    }

    function xFor(index, count, pad, plotW) {
      if (count <= 1) return pad.left + plotW / 2;
      return pad.left + (plotW * index) / (count - 1);
    }

    function drawHover(ctx, state, index) {
      const point = state.points[index];
      const x = xFor(index, state.points.length, state.pad, state.plotW);
      ctx.save();
      ctx.strokeStyle = "rgba(23, 33, 27, 0.42)";
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(x, state.pad.top);
      ctx.lineTo(x, state.pad.top + state.plotH);
      ctx.stroke();
      ctx.setLineDash([]);
      if (!state.activeMetric || state.activeMetric === "temperature") {
        drawHoverDot(ctx, x, point.temperature_c, "#a12828", state);
      }
      if (!state.activeMetric || state.activeMetric === "wind") {
        drawHoverDot(ctx, x, point.wind_speed_kmh, "#1f7a4d", state);
      }
      if (!state.activeMetric || state.activeMetric === "gusts") {
        drawHoverDot(ctx, x, point.wind_gust_kmh, "#bc7a00", state);
      }
      if (!state.activeMetric || state.activeMetric === "uv") {
        drawHoverDot(ctx, x, state.activeMetric === "uv" ? Number(point.uv_index || 0) : Number(point.uv_index || 0) * 4, "#6d5bd0", state);
      }
      ctx.restore();
    }

    function drawHoverDot(ctx, x, value, color, state) {
      const y = state.pad.top + state.plotH - ((Number(value || 0) - state.leftMin) / Math.max(1, state.leftMax - state.leftMin)) * state.plotH;
      ctx.fillStyle = color;
      ctx.strokeStyle = "white";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    const timelineCanvas = document.querySelector("#timelineChart");
    const timelineTooltip = document.querySelector("#timelineTooltip");
    timelineCanvas.addEventListener("mousemove", (event) => {
      if (!timelineState || !timelineState.points.length) return;
      const rect = timelineCanvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const rawIndex = Math.round(((x - timelineState.pad.left) / Math.max(1, timelineState.plotW)) * (timelineState.points.length - 1));
      const index = Math.max(0, Math.min(timelineState.points.length - 1, rawIndex));
      renderTimeline(timelineState.points, index, activeTrendMetric);
      showTimelineTooltip(index, event.clientX - rect.left, event.clientY - rect.top);
    });
    timelineCanvas.addEventListener("mouseleave", () => {
      if (timelineState) renderTimeline(timelineState.points, null, activeTrendMetric);
      timelineTooltip.style.display = "none";
    });

    function showTimelineTooltip(index, x, y) {
      const point = timelineState.points[index];
      timelineTooltip.innerHTML = `
        <strong>${new Date(point.time).toLocaleString([], { hour: "numeric", minute: "2-digit" })}</strong>
        <span><em>Temp</em><b>${fmt(point.temperature_c, 1)} C</b></span>
        <span><em>Wind</em><b>${fmt(point.wind_speed_kmh, 1)} km/h</b></span>
        <span><em>Gusts</em><b>${fmt(point.wind_gust_kmh, 1)} km/h</b></span>
        <span><em>UV</em><b>${point.uv_index === null || point.uv_index === undefined ? "--" : fmt(point.uv_index, 1)}</b></span>
        <span><em>Rain</em><b>${fmt(point.precipitation_mm, 2)} mm/h</b></span>
      `;
      const container = timelineCanvas.parentElement.getBoundingClientRect();
      const tooltipWidth = 180;
      const left = Math.min(Math.max(12, x + 14), container.width - tooltipWidth - 12);
      const top = y < 110 ? y + 18 : y - 118;
      timelineTooltip.style.left = `${left}px`;
      timelineTooltip.style.top = `${Math.max(12, top)}px`;
      timelineTooltip.style.display = "block";
    }

    function renderHeatmapLoading() {
      document.querySelector("#heatmapSummary").textContent = "Loading map...";
      const mapList = document.querySelector("#mapList");
      mapList.replaceChildren();
      const item = document.createElement("div");
      item.className = "map-item";
      item.innerHTML = `<span>Preparing nearby locations<small>Scores load after the forecast check</small></span>`;
      mapList.appendChild(item);
      if (typeof L !== "undefined") {
        ensureMap();
        map.setView([47.6062, -122.3321], 9, { animate: false });
        setTimeout(() => map.invalidateSize(), 0);
      }
      if (markerLayer) markerLayer.clearLayers();
      if (pinLayer) pinLayer.clearLayers();
    }

    function renderHeatmapShell(selectedLocation, activity) {
      if (typeof L === "undefined") return;
      ensureMap();
      markerLayer.clearLayers();
      pinLayer.clearLayers();
      addDropPin(selectedLocation);
      centerMapOnSearch(selectedLocation, activity);
      setTimeout(() => map.invalidateSize(), 0);
      document.querySelector("#heatmapSummary").textContent = "Loading nearby locations...";
    }

    function renderNearbyHeatmap(payload, selectedLocation) {
      if (typeof L === "undefined") {
        renderNearbyFallbackMap(payload, selectedLocation);
        return;
      }
      ensureMap();
      markerLayer.clearLayers();
      pinLayer.clearLayers();
      const points = payload.points || [];
      points.forEach((point) => {
        const marker = L.circleMarker([point.latitude, point.longitude], {
          radius: 8,
          color: "#657069",
          fillColor: "#657069",
          fillOpacity: point.name === selectedLocation.name ? 0.54 : 0.28,
          weight: point.name === selectedLocation.name ? 3 : 1,
        });
        marker.bindPopup(`
          <strong>${point.name}</strong><br>
          Scoring forecast...<br>
          ${point.distance_km === undefined ? "" : `${fmt(point.distance_km, 1)} km away`}
        `);
        marker.addTo(markerLayer);
      });
      addDropPin(selectedLocation);
      centerMapOnSearch(selectedLocation, payload.activity);
      document.querySelector("#heatmapSummary").textContent = `${payload.count} nearby ${payload.activity} locations | scoring weather...`;
      renderPendingMapList(payload);
    }

    function renderNearbyFallbackMap(payload, selectedLocation) {
      const mapEl = document.querySelector("#map");
      mapEl.className = "fallback-map";
      mapEl.replaceChildren();
      const centerLat = Number(selectedLocation.latitude);
      const centerLon = Number(selectedLocation.longitude);
      const latSpan = 0.55;
      const lonSpan = 0.85;
      (payload.points || []).forEach((point) => {
        const x = clampPercent(50 + ((point.longitude - centerLon) / lonSpan) * 80);
        const y = clampPercent(50 - ((point.latitude - centerLat) / latSpan) * 80);
        const bubble = document.createElement("button");
        bubble.type = "button";
        bubble.className = "bubble";
        bubble.style.left = `${x}%`;
        bubble.style.top = `${y}%`;
        bubble.style.setProperty("--size", "34px");
        bubble.style.setProperty("--color", "#657069");
        bubble.title = `${point.name}: scoring forecast`;
        bubble.textContent = "...";
        mapEl.appendChild(bubble);
      });
      const pin = document.createElement("span");
      pin.className = "fallback-pin";
      pin.title = `Searched: ${selectedLocation.name}`;
      pin.style.setProperty("--x", `50%`);
      pin.style.setProperty("--y", `50%`);
      mapEl.appendChild(pin);
      document.querySelector("#heatmapSummary").textContent = `${payload.count} nearby ${payload.activity} locations | scoring weather...`;
      renderPendingMapList(payload);
    }

    function renderHeatmapError(err) {
      document.querySelector("#heatmapSummary").textContent = "Heatmap unavailable";
      const mapList = document.querySelector("#mapList");
      mapList.replaceChildren();
      const item = document.createElement("div");
      item.className = "map-item";
      item.innerHTML = `<span>Could not load heatmap<small>${err.message || "Try again later"}</small></span>`;
      mapList.appendChild(item);
    }

    function renderHeatmap(payload, selectedLocation) {
      if (typeof L === "undefined") {
        renderFallbackMap(payload, selectedLocation);
        return;
      }
      ensureMap();
      markerLayer.clearLayers();
      pinLayer.clearLayers();
      const valid = payload.points.filter((point) => point.score !== undefined);
      valid.forEach((point) => {
        const color = scoreColor(point.score);
        const marker = L.circleMarker([point.latitude, point.longitude], {
          radius: 9 + point.score / 10,
          color,
          fillColor: color,
          fillOpacity: point.name === selectedLocation.name ? 0.86 : 0.58,
          weight: point.name === selectedLocation.name ? 3 : 1,
        });
        marker.bindPopup(`
          <strong>${point.name}</strong><br>
          ${point.decision} | ${point.score}/100<br>
          ${point.best_window}<br>
          Rain ${fmt(point.precipitation_mm, 2)} mm/h, wind ${fmt(point.wind_speed_kmh, 1)} km/h
        `);
        marker.addTo(markerLayer);
      });
      addDropPin(selectedLocation);
      centerMapOnSearch(selectedLocation, payload.activity);
      document.querySelector("#heatmapSummary").textContent = `${payload.count} ${payload.activity} locations | avg ${payload.average_score ?? "--"}/100`;

      renderMapList(payload);
    }

    function renderFallbackMap(payload, selectedLocation) {
      const mapEl = document.querySelector("#map");
      mapEl.className = "fallback-map";
      mapEl.replaceChildren();

      const valid = payload.points.filter((point) => point.score !== undefined);
      if (!valid.length) {
        document.querySelector("#heatmapSummary").textContent = "No scored locations available";
        renderMapList(payload);
        return;
      }
      const centerLat = Number(selectedLocation.latitude);
      const centerLon = Number(selectedLocation.longitude);
      const latSpan = 0.55;
      const lonSpan = 0.85;

      valid.forEach((point) => {
        const x = clampPercent(50 + ((point.longitude - centerLon) / lonSpan) * 80);
        const y = clampPercent(50 - ((point.latitude - centerLat) / latSpan) * 80);
        const bubble = document.createElement("button");
        bubble.type = "button";
        bubble.className = "bubble";
        bubble.style.left = `${x}%`;
        bubble.style.top = `${y}%`;
        bubble.style.setProperty("--size", `${32 + point.score / 2}px`);
        bubble.style.setProperty("--color", scoreColor(point.score));
        bubble.title = `${point.name}: ${point.score}/100`;
        bubble.textContent = point.score;
        if (point.name === selectedLocation.name) {
          bubble.style.outline = "3px solid #17211b";
        }
        mapEl.appendChild(bubble);
      });
      const pinY = 50;
      const pin = document.createElement("span");
      pin.className = "fallback-pin";
      pin.title = `Searched: ${selectedLocation.name}`;
      pin.style.setProperty("--x", `50%`);
      pin.style.setProperty("--y", `${pinY}%`);
      mapEl.appendChild(pin);
      document.querySelector("#heatmapSummary").textContent = `${payload.count} ${payload.activity} locations | avg ${payload.average_score ?? "--"}/100`;
      renderMapList(payload);
    }

    function addDropPin(location) {
      if (!location || location.latitude === undefined || location.longitude === undefined) return;
      const icon = L.divIcon({
        className: "",
        html: '<div class="drop-pin"></div>',
        iconSize: [28, 28],
        iconAnchor: [14, 28],
        popupAnchor: [0, -28],
      });
      L.marker([location.latitude, location.longitude], { icon })
        .bindPopup(`<strong>Searched location</strong><br>${location.name}`)
        .addTo(pinLayer);
    }

    function centerMapOnSearch(location, activity) {
      if (!location || location.latitude === undefined || location.longitude === undefined) return;
      const zoom = activity === "golf" ? 11 : activity === "tennis" ? 13 : 10;
      map.setView([location.latitude, location.longitude], zoom, { animate: false });
    }

    function clampPercent(value) {
      return Math.max(8, Math.min(92, value));
    }

    function renderMapList(payload) {
      const mapList = document.querySelector("#mapList");
      mapList.replaceChildren();
      payload.points.forEach((point) => {
        const item = document.createElement("div");
        item.className = "map-item";
        if (point.score === undefined) {
          item.innerHTML = `<span>${point.name}<small>${point.error}</small></span><strong>--</strong>`;
        } else {
          item.innerHTML = `<span>${point.name}<small>${point.decision} | ${point.best_window}</small></span><strong style="color:${scoreColor(point.score)}">${point.score}</strong>`;
        }
        mapList.appendChild(item);
      });
    }

    function renderPendingMapList(payload) {
      const mapList = document.querySelector("#mapList");
      mapList.replaceChildren();
      (payload.points || []).forEach((point) => {
        const item = document.createElement("div");
        item.className = "map-item";
        item.innerHTML = `<span>${point.name}<small>${point.distance_km === undefined ? "Scoring forecast" : `${fmt(point.distance_km, 1)} km away | scoring forecast`}</small></span><strong>...</strong>`;
        mapList.appendChild(item);
      });
    }

    function ensureMap() {
      if (map) return;
      map = L.map("map", { scrollWheelZoom: false, zoomControl: true }).setView([47.55, -122.1], 10);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 14,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);
      markerLayer = L.layerGroup().addTo(map);
      pinLayer = L.layerGroup().addTo(map);
    }

    function scoreColor(score) {
      if (score >= 75) return "#1f7a4d";
      if (score >= 45) return "#bc7a00";
      return "#a12828";
    }

    function fmt(value, digits) {
      return Number(value || 0).toFixed(digits);
    }

    function shortTime(value) {
      return new Date(value).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    }

    function formatDefaultTime(date) {
      const year = date.getFullYear();
      const month = String(date.getMonth() + 1).padStart(2, "0");
      const day = String(date.getDate()).padStart(2, "0");
      let hours = date.getHours();
      const minutes = String(date.getMinutes()).padStart(2, "0");
      const suffix = hours >= 12 ? "PM" : "AM";
      hours = hours % 12 || 12;
      return `${year}-${month}-${day} ${hours}:${minutes} ${suffix}`;
    }

    function formatPickerDate(date) {
      const year = date.getFullYear();
      const month = String(date.getMonth() + 1).padStart(2, "0");
      const day = String(date.getDate()).padStart(2, "0");
      return `${year}-${month}-${day}`;
    }

    function populateHourOptions() {
      timeHourPicker.replaceChildren();
      for (let hour = 0; hour < 24; hour += 1) {
        const option = document.createElement("option");
        option.value = String(hour).padStart(2, "0");
        option.textContent = new Date(2000, 0, 1, hour, 0, 0, 0).toLocaleTimeString([], { hour: "numeric" });
        timeHourPicker.appendChild(option);
      }
    }

    function setPickerControls(date) {
      timeDatePicker.value = formatPickerDate(date);
      timeHourPicker.value = String(date.getHours()).padStart(2, "0");
      timeMinutePicker.value = date.getMinutes() >= 30 ? "30" : "00";
    }

    function parsePickerTime(datePart, hourPart, minutePart) {
      if (!datePart || !hourPart || !minutePart) return null;
      const [year, month, day] = datePart.split("-").map(Number);
      const hour = Number(hourPart);
      const minute = Number(minutePart);
      return new Date(year, month - 1, day, hour, minute, 0, 0);
    }

    function showTimePicker() {
      timePickerPanel.classList.add("is-open");
      timePickerPanel.setAttribute("aria-hidden", "false");
    }

    function hideTimePicker() {
      timePickerPanel.classList.remove("is-open");
      timePickerPanel.setAttribute("aria-hidden", "true");
    }

    function defaultPlannerTime() {
      const date = new Date();
      date.setDate(date.getDate() + 1);
      date.setHours(9, 0, 0, 0);
      return date;
    }

    function labelize(value) {
      return value.replaceAll("_", " ").replace(/\\b\\w/g, (letter) => letter.toUpperCase());
    }

    function activityName(value) {
      const labels = LANGUAGE === "zh"
        ? { golf: "高尔夫", hiking: "徒步", tennis: "网球" }
        : { golf: "golf", hiking: "hiking", tennis: "tennis" };
      return labels[value] || value;
    }

    function escapeHtml(value) {
      return String(value || "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    }
  </script>
</body>
</html>
""",
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


@app.get("/zh", response_class=HTMLResponse)
def homepage_zh() -> HTMLResponse:
    response = homepage()
    html = response.body.decode("utf-8")
    replacements = {
        '<html lang="en">': '<html lang="zh-CN">',
        "<title>Outdoor Weather Agent</title>": "<title>户外天气助手</title>",
        '<nav class="header-actions" aria-label="Feedback">': '<nav class="header-actions" aria-label="反馈与语言">',
        '<button class="language-button" type="button" aria-haspopup="true">English</button>': '<button class="language-button" type="button" aria-haspopup="true">中文</button>',
        '<a class="is-active" href="/" role="menuitem">English</a>': '<a href="/" role="menuitem">English</a>',
        '<a href="/zh" role="menuitem">中文</a>': '<a class="is-active" href="/zh" role="menuitem">中文</a>',
        '<a class="feedback-link" href="/feedback">Feedback</a>': '<a class="feedback-link" href="/feedback/zh">反馈</a>',
        "<h1>Plan With Weather</h1>": "<h1>户外天气助手</h1>",
        "<p>Plan your next outdoor window with weather-aware guidance, nearby options, and clear go/no-go recommendations.</p>": "<p>用天气评分、附近地点和清晰行动建议，规划下一次户外活动窗口。</p>",
        "Where are you going?": "你要去哪里？",
        'placeholder="Search a trail, park, course, or address"': 'placeholder="搜索步道、公园、球场或地址"',
        "What activity?": "做什么活动？",
        '<option value="golf">Golf</option>': '<option value="golf">高尔夫</option>',
        '<option value="hiking">Hiking</option>': '<option value="hiking">徒步</option>',
        '<option value="tennis">Tennis</option>': '<option value="tennis">网球</option>',
        "What time?": "什么时间？",
        ">Pick</button>": ">选择</button>",
        ">Cancel</button>": ">取消</button>",
        ">Apply</button>": ">应用</button>",
        "\n        Hours\n        <input name=\"window_hours\"": "\n        小时\n        <input name=\"window_hours\"",
        ">Check</button>": ">查看</button>",
        '<span class="meta-label">Location</span>': '<span class="meta-label">地点</span>',
        '<span class="meta-label">Start</span>': '<span class="meta-label">开始</span>',
        '<span class="meta-label">Window</span>': '<span class="meta-label">窗口</span>',
        "<h2>Score Drivers</h2>": "<h2>评分因素</h2>",
        '<small id="componentLabel">Activity model</small>': '<small id="componentLabel">活动模型</small>',
        "<h2>Current Conditions</h2>": "<h2>当前天气</h2>",
        "<small>Hover a metric to isolate the trend</small>": "<small>悬停指标可单独查看趋势</small>",
        "<span>Temperature</span>": "<span>温度</span>",
        "<span>Rain</span>": "<span>降雨</span>",
        "<span>Wind</span>": "<span>风速</span>",
        "<span>Gusts</span>": "<span>阵风</span>",
        "<span>Visibility</span>": "<span>能见度</span>",
        "<span>Cloud</span>": "<span>云量</span>",
        "<span>UV Index</span>": "<span>紫外线</span>",
        "<h2>Action Plan</h2>": "<h2>行动计划</h2>",
        "<h3>Timing</h3>": "<h3>时间安排</h3>",
        "<h3>Gear</h3>": "<h3>装备</h3>",
        "<h3>Risk Handling</h3>": "<h3>风险处理</h3>",
        ">Summary</h3>": ">摘要</h3>",
        ">Risks</h3>": ">风险</h3>",
        "<h2>Location Heatmap</h2>": "<h2>地点热力图</h2>",
        '<small id="heatmapSummary">Scores for curated MVP locations</small>': '<small id="heatmapSummary">附近地点天气评分</small>',
        "<h2 id=\"trendPopoverTitle\">Window Trend</h2>": "<h2 id=\"trendPopoverTitle\">窗口趋势</h2>",
        '<small id="timelineSummary">Hover a metric card to preview its trend</small>': '<small id="timelineSummary">悬停指标卡片查看趋势</small>',
        'const LANGUAGE = "en";': 'const LANGUAGE = "zh";',
        'let timelineSummaryText = "Hover a metric card to isolate that trend";': 'let timelineSummaryText = "悬停指标卡片可单独查看趋势";',
        'button.textContent = "Checking";': 'button.textContent = "查看中";',
        'button.textContent = "Check";': 'button.textContent = "查看";',
        '"Saved destination"': '"已保存地点"',
        '"place"': '"地点"',
        '"Request failed."': '"请求失败。"',
        'document.querySelector("#decision").textContent = "Checking";': 'document.querySelector("#decision").textContent = "查看中";',
        'document.querySelector("#summary").textContent = "Fetching forecast and evaluating conditions";': 'document.querySelector("#summary").textContent = "正在获取预报并评估天气";',
        'document.querySelector("#componentLabel").textContent = "Scoring";': 'document.querySelector("#componentLabel").textContent = "评分中";',
        "Loading score drivers": "正在加载评分因素",
        "Forecast request in progress": "正在请求天气预报",
        'document.querySelector("#actionPrimary").textContent = "Building action plan...";': 'document.querySelector("#actionPrimary").textContent = "正在生成行动计划...";',
        '"Loading timing guidance."': '"正在加载时间建议。"',
        '"Loading gear guidance."': '"正在加载装备建议。"',
        '"Loading risk handling."': '"正在加载风险处理建议。"',
        'document.querySelector("#recommendation").textContent = "Loading summary...";': 'document.querySelector("#recommendation").textContent = "正在加载摘要...";',
        '"Loading risks."': '"正在加载风险。"',
        '"No major weather risks detected in this window."': '"这个窗口内没有发现主要天气风险。"',
        '"Review the recommendation before leaving"': '"出发前先查看建议"',
        '"No special action needed."': '"无需特别操作。"',
        'temperature: "Temperature"': 'temperature: "温度"',
        'rain: "Rain"': 'rain: "降雨"',
        'wind: "Wind"': 'wind: "风速"',
        'gusts: "Gusts"': 'gusts: "阵风"',
        'uv: "UV Index"': 'uv: "紫外线"',
        'document.querySelector("#trendPopoverTitle").textContent = `${trendLabels[metric]} Trend`;': 'document.querySelector("#trendPopoverTitle").textContent = `${trendLabels[metric]}趋势`;',
        '"No hourly timeline available for this range."': '"这个范围内没有逐小时天气数据。"',
        'document.querySelector("#heatmapSummary").textContent = "Loading map...";': 'document.querySelector("#heatmapSummary").textContent = "正在加载地图...";',
        "Preparing nearby locations": "正在准备附近地点",
        "Scores load after the forecast check": "天气检查后加载评分",
        'document.querySelector("#heatmapSummary").textContent = "Loading nearby locations...";': 'document.querySelector("#heatmapSummary").textContent = "正在加载附近地点...";',
        "Scoring forecast...": "正在评分天气...",
        "km away": "公里外",
        "nearby ${payload.activity} locations | scoring weather...": "${activityName(payload.activity)}附近地点 | 正在评分天气...",
        "Heatmap unavailable": "热力图不可用",
        "Could not load heatmap": "无法加载热力图",
        "Try again later": "请稍后再试",
        "No scored locations available": "没有可评分地点",
        "Searched location": "搜索地点",
        "Scoring forecast": "正在评分天气",
        "Rain ": "降雨 ",
        "wind ": "风速 ",
        "Temp": "温度",
        "Gusts": "阵风",
    }
    for old, new in replacements.items():
        html = html.replace(old, new)
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/feedback", response_class=HTMLResponse)
def feedback_page(
    x_vercel_ip_country: Optional[str] = Header(None, alias="X-Vercel-IP-Country"),
    cf_ipcountry: Optional[str] = Header(None, alias="CF-IPCountry"),
    x_country_code: Optional[str] = Header(None, alias="X-Country-Code"),
) -> HTMLResponse:
    if _language_from_geo(
        x_vercel_ip_country=x_vercel_ip_country,
        cf_ipcountry=cf_ipcountry,
        x_country_code=x_country_code,
    ) == "zh":
        return feedback_page_zh()
    return HTMLResponse(
        content="""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Feedback | Plan With Weather</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f6f7f2;
      --ink: #17211b;
      --muted: #657069;
      --line: #d9ded7;
      --panel: #ffffff;
      --accent: #1f7a4d;
      --accent-dark: #16583a;
      --red: #a12828;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background:
        linear-gradient(180deg, #ffffff 0, var(--bg) 340px),
        var(--bg);
      color: var(--ink);
      font: 16px/1.5 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    main {
      width: min(760px, calc(100% - 32px));
      margin: 0 auto;
      padding: 28px 0 48px;
    }
    header {
      display: flex;
      justify-content: space-between;
      gap: 18px;
      align-items: end;
      margin-bottom: 20px;
    }
    h1 {
      margin: 0 0 8px;
      font-size: clamp(2rem, 5vw, 3.75rem);
      line-height: 1;
      letter-spacing: 0;
    }
    p {
      margin: 0;
      color: var(--muted);
      max-width: 620px;
    }
    a {
      color: var(--accent-dark);
      font-weight: 800;
      text-decoration: none;
    }
    .back-link {
      min-height: 40px;
      display: inline-grid;
      place-items: center;
      padding: 0 14px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
      white-space: nowrap;
    }
    .panel {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
      box-shadow: 0 1px 0 rgb(23 33 27 / 4%);
    }
    .panel-title {
      display: flex;
      justify-content: space-between;
      gap: 14px;
      align-items: center;
      padding: 16px;
      border-bottom: 1px solid var(--line);
    }
    .panel-title h2 {
      margin: 0;
      font-size: 1.15rem;
      line-height: 1.15;
      letter-spacing: 0;
    }
    .panel-title small {
      color: var(--muted);
      font-weight: 650;
    }
    form {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
      padding: 16px;
    }
    label {
      display: grid;
      gap: 6px;
      color: var(--muted);
      font-size: 0.85rem;
      font-weight: 650;
    }
    input, select, textarea, button {
      width: 100%;
      border-radius: 6px;
      font: inherit;
    }
    input, select, textarea {
      border: 1px solid var(--line);
      padding: 0 12px;
      background: #fff;
      color: var(--ink);
    }
    input, select, button {
      min-height: 44px;
    }
    textarea {
      min-height: 180px;
      padding: 10px 12px;
      resize: vertical;
    }
    button {
      border: 0;
      padding: 0 16px;
      background: var(--accent);
      color: white;
      font-weight: 750;
      cursor: pointer;
    }
    button:hover { background: var(--accent-dark); }
    button:disabled { opacity: 0.65; cursor: wait; }
    .wide { grid-column: 1 / -1; }
    .actions {
      grid-column: 1 / -1;
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 12px;
      align-items: center;
    }
    .status {
      min-height: 22px;
      color: var(--muted);
      font-weight: 650;
    }
    .status.is-error { color: var(--red); }
    .status.is-success { color: var(--accent-dark); }
    @media (max-width: 640px) {
      header, form, .actions { grid-template-columns: 1fr; display: grid; }
      .back-link { justify-self: start; }
    }
  </style>
  <script>
    window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };
  </script>
  <script defer src="/_vercel/insights/script.js"></script>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Feedback</h1>
        <p>Tell us what was confusing, inaccurate, slow, or missing.</p>
      </div>
      <a class="back-link" href="/">Back to planner</a>
    </header>

    <section class="panel" aria-labelledby="feedbackTitle">
      <div class="panel-title">
        <div>
          <h2 id="feedbackTitle">Plan With Weather</h2>
          <small>Feedback goes straight into the product backlog</small>
        </div>
      </div>
      <form id="feedbackForm">
        <label>
          Type
          <select name="feedback_type">
            <option value="general">General</option>
            <option value="bug">Bug</option>
            <option value="wrong_weather">Weather looks wrong</option>
            <option value="idea">Idea</option>
          </select>
        </label>
        <label>
          Rating
          <select name="rating">
            <option value="">No rating</option>
            <option value="5">5 - Great</option>
            <option value="4">4 - Good</option>
            <option value="3">3 - Mixed</option>
            <option value="2">2 - Rough</option>
            <option value="1">1 - Bad</option>
          </select>
        </label>
        <label>
          Location
          <input name="location" autocomplete="off" placeholder="Optional" />
        </label>
        <label>
          Email
          <input name="email" type="email" autocomplete="email" placeholder="Optional" />
        </label>
        <label class="wide">
          Message
          <textarea name="message" maxlength="2000" placeholder="What should be better?"></textarea>
        </label>
        <div class="actions">
          <div id="feedbackStatus" class="status" aria-live="polite"></div>
          <button type="submit">Send feedback</button>
        </div>
      </form>
    </section>
  </main>

  <script>
    const form = document.querySelector("#feedbackForm");
    const status = document.querySelector("#feedbackStatus");
    const button = form.querySelector("button");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      status.classList.remove("is-error", "is-success");
      status.textContent = "";
      button.disabled = true;
      button.textContent = "Sending";

      const formData = Object.fromEntries(new FormData(form).entries());
      const payload = {
        feedback_type: formData.feedback_type || "general",
        message: String(formData.message || "").trim(),
        email: String(formData.email || "").trim() || null,
        rating: formData.rating ? Number(formData.rating) : null,
        location: String(formData.location || "").trim() || null,
        page_url: window.location.href,
      };

      try {
        const response = await fetch("/api/feedback", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const body = await response.json();
        if (!response.ok) {
          throw new Error(body.detail || "Could not send feedback.");
        }
        status.textContent = "Thanks, feedback sent.";
        status.classList.add("is-success");
        form.elements.message.value = "";
      } catch (err) {
        status.textContent = err.message || "Could not send feedback.";
        status.classList.add("is-error");
      } finally {
        button.disabled = false;
        button.textContent = "Send feedback";
      }
    });
  </script>
</body>
</html>
""",
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


@app.get("/feedback/zh", response_class=HTMLResponse)
def feedback_page_zh() -> HTMLResponse:
    response = feedback_page()
    html = response.body.decode("utf-8")
    replacements = {
        '<html lang="en">': '<html lang="zh-CN">',
        "<title>Feedback | Plan With Weather</title>": "<title>反馈 | 户外天气助手</title>",
        "<h1>Feedback</h1>": "<h1>反馈</h1>",
        "<p>Tell us what was confusing, inaccurate, slow, or missing.</p>": "<p>告诉我们哪里让你困惑、不准确、太慢，或还缺了什么。</p>",
        '<a class="back-link" href="/">Back to planner</a>': '<a class="back-link" href="/zh">返回规划器</a>',
        '<h2 id="feedbackTitle">Plan With Weather</h2>': '<h2 id="feedbackTitle">户外天气助手</h2>',
        "<small>Feedback goes straight into the product backlog</small>": "<small>反馈会进入产品待办列表</small>",
        ">Type\n": ">类型\n",
        '<option value="general">General</option>': '<option value="general">一般反馈</option>',
        '<option value="bug">Bug</option>': '<option value="bug">问题</option>',
        '<option value="wrong_weather">Weather looks wrong</option>': '<option value="wrong_weather">天气看起来不对</option>',
        '<option value="idea">Idea</option>': '<option value="idea">想法</option>',
        ">Rating\n": ">评分\n",
        '<option value="">No rating</option>': '<option value="">不评分</option>',
        '<option value="5">5 - Great</option>': '<option value="5">5 - 很好</option>',
        '<option value="4">4 - Good</option>': '<option value="4">4 - 不错</option>',
        '<option value="3">3 - Mixed</option>': '<option value="3">3 - 一般</option>',
        '<option value="2">2 - Rough</option>': '<option value="2">2 - 有点粗糙</option>',
        '<option value="1">1 - Bad</option>': '<option value="1">1 - 不好</option>',
        ">Location\n": ">地点\n",
        ">Email\n": ">邮箱\n",
        ">Message\n": ">反馈内容\n",
        'placeholder="Optional"': 'placeholder="选填"',
        'placeholder="What should be better?"': 'placeholder="哪里可以做得更好？"',
        ">Send feedback</button>": ">发送反馈</button>",
        'button.textContent = "Sending";': 'button.textContent = "发送中";',
        '"Could not send feedback."': '"无法发送反馈。"',
        'status.textContent = "Thanks, feedback sent.";': 'status.textContent = "谢谢，反馈已发送。";',
        'button.textContent = "Send feedback";': 'button.textContent = "发送反馈";',
    }
    for old, new in replacements.items():
        html = html.replace(old, new)
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


@app.get("/locations")
def locations() -> dict:
    return {"locations": list_known_locations()}


@app.get("/api/destinations/suggest")
def destination_suggestions(
    q: str = Query("", min_length=0),
    limit: int = Query(8, ge=1, le=20),
    activity: Optional[str] = Query(None),
) -> dict:
    return {"suggestions": suggest_destinations(q, limit, activity=activity)}


@app.post("/api/destinations/refresh")
def refresh_destinations(x_admin_token: Optional[str] = Header(None)) -> dict:
    expected_token = os.getenv("ADMIN_REFRESH_TOKEN")
    if not expected_token or x_admin_token != expected_token:
        raise HTTPException(status_code=403, detail="Forbidden")
    refresh_destination_index(rebuild=True)
    return {"status": "ok"}


@app.post("/api/feedback")
def submit_feedback(request: FeedbackRequest, user_agent: Optional[str] = Header(None)) -> dict:
    payload = request.model_dump()
    payload["user_agent"] = user_agent
    if not log_user_feedback(payload):
        raise HTTPException(status_code=502, detail="Could not save feedback. Please try again later.")
    return {"status": "ok"}


@app.post("/api/nearby-locations")
def nearby_locations(
    request: NearbyLocationsRequest,
    x_vercel_ip_country: Optional[str] = Header(None, alias="X-Vercel-IP-Country"),
    cf_ipcountry: Optional[str] = Header(None, alias="CF-IPCountry"),
    x_country_code: Optional[str] = Header(None, alias="X-Country-Code"),
) -> dict:
    language = _language_from_geo(request.language, x_vercel_ip_country, cf_ipcountry, x_country_code)
    try:
        return nearby_activity_locations_response(
            location_query=request.location or "",
            activity_text=request.activity,
            limit=request.limit or 12,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=translate_error(str(exc), language))
    except Exception:
        raise HTTPException(status_code=502, detail=translate_error("Nearby locations are temporarily unavailable. Please try again later.", language))


@app.post("/plan")
def plan(
    request: ActivityPlanRequest,
    x_vercel_ip_country: Optional[str] = Header(None, alias="X-Vercel-IP-Country"),
    cf_ipcountry: Optional[str] = Header(None, alias="CF-IPCountry"),
    x_country_code: Optional[str] = Header(None, alias="X-Country-Code"),
) -> dict:
    language = _language_from_geo(request.language, x_vercel_ip_country, cf_ipcountry, x_country_code)
    try:
        return plan_activity(
            location_query=request.location,
            target_time_text=request.time,
            activity_text=request.activity,
            window_hours=request.window_hours or 4,
            lang=language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=translate_error(str(exc), language))
    except Exception:
        raise HTTPException(status_code=502, detail=translate_error("Weather data is temporarily unavailable. Please try again later.", language))


@app.post("/api/forecast")
def api_forecast(
    request: ForecastRequest,
    x_vercel_ip_country: Optional[str] = Header(None, alias="X-Vercel-IP-Country"),
    cf_ipcountry: Optional[str] = Header(None, alias="CF-IPCountry"),
    x_country_code: Optional[str] = Header(None, alias="X-Country-Code"),
) -> dict:
    language = _language_from_geo(request.language, x_vercel_ip_country, cf_ipcountry, x_country_code)
    try:
        return forecast_api_response(
            destination=request.destination,
            activity_type=request.activityType,
            start_time=request.startTime,
            end_time=request.endTime,
            lang=language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=translate_error(str(exc), language))
    except Exception:
        raise HTTPException(status_code=500, detail=translate_error("Weather data is temporarily unavailable. Please try again later.", language))


@app.post("/heatmap")
def heatmap(
    request: HeatmapRequest,
    x_vercel_ip_country: Optional[str] = Header(None, alias="X-Vercel-IP-Country"),
    cf_ipcountry: Optional[str] = Header(None, alias="CF-IPCountry"),
    x_country_code: Optional[str] = Header(None, alias="X-Country-Code"),
) -> dict:
    language = _language_from_geo(request.language, x_vercel_ip_country, cf_ipcountry, x_country_code)
    try:
        return score_location_heatmap(
            target_time_text=request.time,
            activity_text=request.activity,
            window_hours=request.window_hours or 4,
            location_query=request.location,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=translate_error(str(exc), language))
    except Exception:
        raise HTTPException(status_code=502, detail=translate_error("Weather data is temporarily unavailable. Please try again later.", language))
