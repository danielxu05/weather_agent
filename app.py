from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .locations import list_known_locations
from .service import plan_activity, score_location_heatmap


class ActivityPlanRequest(BaseModel):
    location: str = Field(..., example="Mount Si")
    time: str = Field(..., example="Saturday 7am")
    activity: str = Field(..., example="hiking")
    window_hours: Optional[int] = Field(4, ge=1, le=12)


class HeatmapRequest(BaseModel):
    time: str = Field(..., example="2026-05-17 4:00 PM")
    activity: str = Field(..., example="hiking")
    window_hours: Optional[int] = Field(4, ge=1, le=12)


app = FastAPI(
    title="Outdoor Weather Agent MVP",
    description="Decision-focused outdoor weather recommendations for Seattle-area hiking and golf.",
    version="0.1.0",
)


@app.get("/", response_class=HTMLResponse)
def homepage() -> str:
    return """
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
      padding: 36px 0 48px;
    }
    header {
      display: flex;
      justify-content: space-between;
      gap: 24px;
      align-items: end;
      margin-bottom: 20px;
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
      grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.05fr);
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
      padding: 22px;
      min-height: 238px;
      display: grid;
      align-content: space-between;
      gap: 18px;
    }
    .decision-row {
      display: flex;
      justify-content: space-between;
      gap: 18px;
      align-items: start;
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
    .action-block li::before,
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
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 8px;
      margin-top: 14px;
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
      grid-template-columns: minmax(320px, 0.72fr) minmax(0, 1.28fr);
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
      header, .top-grid, .lower-grid { grid-template-columns: 1fr; display: grid; }
      form { grid-template-columns: 1fr 1fr; }
      .metric-grid, .weather-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .bar-row { grid-template-columns: 110px minmax(0, 1fr) 40px; }
    }
    @media (max-width: 560px) {
      main { width: min(100% - 24px, 1180px); padding-top: 24px; }
      form, .metric-grid, .weather-strip { grid-template-columns: 1fr; }
      .decision-row { display: grid; }
      .score-ring { width: 112px; }
      #map { height: 360px; }
    }
  </style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Outdoor Weather Agent</h1>
        <p>Decision-focused planning for Seattle-area hikes and tee times, with score drivers and a location heatmap.</p>
      </div>
    </header>

    <form id="planner">
      <label>
        Where are you going?
        <input name="location" value="Mount Si" autocomplete="off" />
      </label>
      <label>
        What activity?
        <select name="activity">
          <option value="hiking">Hiking</option>
          <option value="golf">Golf</option>
        </select>
      </label>
      <label>
        What time?
        <input name="time" value="2026-05-17 4:00 PM" autocomplete="off" />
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
            <div>
              <div id="decision" class="decision"></div>
              <p id="summary"></p>
            </div>
            <div id="scoreRing" class="score-ring" style="--score-deg: 0deg;"><span id="score">0</span></div>
          </div>
          <div class="metric-grid">
            <div class="metric trend-trigger" data-trend="temperature" tabindex="0"><span>Temperature</span><strong id="metricTemp">--</strong></div>
            <div class="metric trend-trigger" data-trend="rain" tabindex="0"><span>Rain</span><strong id="metricRain">--</strong></div>
            <div class="metric trend-trigger" data-trend="wind" tabindex="0"><span>Wind</span><strong id="metricWind">--</strong></div>
            <div class="metric trend-trigger" data-trend="gusts" tabindex="0"><span>Gusts</span><strong id="metricGusts">--</strong></div>
          </div>
        </article>

        <article class="panel">
          <div class="panel-title">
            <h2>Score Drivers</h2>
            <small id="componentLabel">Activity model</small>
          </div>
          <div class="panel-body">
            <div id="componentBars" class="bars"></div>
            <div class="weather-strip">
              <div class="weather-cell"><span>Selected</span><strong id="selectedTime">--</strong></div>
              <div class="weather-cell"><span>Window</span><strong id="bestWindow">--</strong></div>
              <div class="weather-cell"><span>Visibility</span><strong id="metricVisibility">--</strong></div>
              <div class="weather-cell"><span>Cloud</span><strong id="metricCloud">--</strong></div>
              <div class="weather-cell trend-trigger" data-trend="uv" tabindex="0"><span>UV Index</span><strong id="metricUv">--</strong></div>
            </div>
          </div>
        </article>
      </div>

      <article class="panel timeline-panel">
        <div class="panel-title">
          <div>
            <h2>Window Trend</h2>
            <small id="timelineSummary">Hover a metric card to isolate that trend</small>
          </div>
          <div class="chart-legend">
            <span><i class="legend-line" style="--color:#a12828"></i>Temp</span>
            <span><i class="legend-line" style="--color:#1f7a4d"></i>Wind</span>
            <span><i class="legend-line" style="--color:#bc7a00"></i>Gusts</span>
            <span><i class="legend-line" style="--color:#6d5bd0"></i>UV</span>
            <span><i class="legend-bar"></i>Rain</span>
          </div>
        </div>
        <div class="panel-body chart-wrap">
          <canvas id="timelineChart" width="1000" height="280"></canvas>
          <div id="timelineTooltip" class="chart-tooltip"></div>
        </div>
      </article>

      <div class="lower-grid">
        <article class="panel">
          <div class="panel-title">
            <h2>Action Plan</h2>
          </div>
          <div class="panel-body">
            <p id="actionPrimary" class="action-primary"></p>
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
            <h3 style="margin-top: 18px; font-size: 1rem;">Summary</h3>
            <p id="recommendation"></p>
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
  </main>

  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script>
    const form = document.querySelector("#planner");
    const button = form.querySelector("button");
    const dashboard = document.querySelector("#dashboard");
    const error = document.querySelector("#error");
    let map;
    let markerLayer;
    let pinLayer;
    let timelineState = null;
    let activeTrendMetric = null;
    let lockedTrendMetric = null;
    let timelineSummaryText = "Hover a metric card to isolate that trend";

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      error.style.display = "none";
      dashboard.style.display = "none";
      button.disabled = true;
      button.textContent = "Checking";

      const data = Object.fromEntries(new FormData(form).entries());
      data.window_hours = Number(data.window_hours || 4);

      try {
        const [planResponse, heatmapResponse] = await Promise.all([
          fetchJson("/plan", data),
          fetchJson("/heatmap", { activity: data.activity, time: data.time, window_hours: data.window_hours }),
        ]);
        renderPlan(planResponse);
        renderHeatmap(heatmapResponse, planResponse.location);
        dashboard.style.display = "grid";
        setTimeout(() => {
          renderTimeline(planResponse.timeline || [], null, activeTrendMetric);
          map && map.invalidateSize();
        }, 50);
      } catch (err) {
        error.textContent = err.message;
        error.style.display = "block";
      } finally {
        button.disabled = false;
        button.textContent = "Check";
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

    function renderPlan(payload) {
      const weather = payload.weather;
      const score = Number(payload.score || 0);
      applyDecisionTheme(payload.decision);
      document.querySelector("#decision").textContent = payload.decision;
      document.querySelector("#score").textContent = `${score}`;
      document.querySelector("#scoreRing").style.setProperty("--score-deg", `${score * 3.6}deg`);
      document.querySelector("#summary").textContent = `${payload.location.name} | ${payload.activity} | ${payload.best_window}`;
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
      document.querySelector("#componentLabel").textContent = `${payload.activity} scoring`;
      timelineSummaryText = `${payload.timeline.length} hourly points during ${payload.best_window}. Hover a metric card to isolate it.`;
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
          <span>${labelize(name)}</span>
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
      card.addEventListener("mouseenter", () => setActiveTrend(card.dataset.trend, false));
      card.addEventListener("focus", () => setActiveTrend(card.dataset.trend, false));
      card.addEventListener("mouseleave", () => {
        if (!lockedTrendMetric) setActiveTrend(null, false);
      });
      card.addEventListener("blur", () => {
        if (!lockedTrendMetric) setActiveTrend(null, false);
      });
      card.addEventListener("click", () => {
        lockedTrendMetric = lockedTrendMetric === card.dataset.trend ? null : card.dataset.trend;
        setActiveTrend(lockedTrendMetric, true);
      });
    });

    function setActiveTrend(metric, locked) {
      activeTrendMetric = metric;
      document.querySelectorAll(".trend-trigger").forEach((card) => {
        card.classList.toggle("is-active", Boolean(metric) && card.dataset.trend === metric);
        card.classList.toggle("is-locked", Boolean(lockedTrendMetric) && card.dataset.trend === lockedTrendMetric);
      });
      if (timelineState) {
        renderTimeline(timelineState.points, null, activeTrendMetric);
      }
      const summary = document.querySelector("#timelineSummary");
      if (metric) {
        summary.textContent = locked ? `Pinned ${trendLabels[metric]} trend. Click it again to restore all metrics.` : `Showing ${trendLabels[metric]} trend. Move off the card to restore all metrics.`;
      } else {
        summary.textContent = timelineSummaryText;
      }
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
      const leftMin = Math.floor(Math.min(...temps, ...winds, ...gusts, ...scaledUvs, 0) / 5) * 5;
      const leftMax = Math.ceil(Math.max(...temps, ...winds, ...gusts, ...scaledUvs, 5) / 5) * 5;
      const rainMax = Math.max(...rains, 0.2);
      timelineState = { points, pad, plotW, plotH, leftMin, leftMax, rainMax, width, height, activeMetric };

      drawGrid(ctx, pad, plotW, plotH, leftMin, leftMax, width);
      if (!activeMetric || activeMetric === "rain") {
        drawRainBars(ctx, points, rains, rainMax, pad, plotW, plotH);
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
      if (!activeMetric || activeMetric === "uv") {
        drawLine(ctx, points, scaledUvs, "#6d5bd0", pad, plotW, plotH, leftMin, leftMax);
      }
      drawXAxis(ctx, points, pad, plotW, height);
      if (hoverIndex !== null) {
        drawHover(ctx, timelineState, hoverIndex);
      }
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
        const value = Math.round(max - ((max - min) * i) / 4);
        ctx.fillText(String(value), 10, y + 4);
      }
    }

    function drawRainBars(ctx, points, values, max, pad, plotW, plotH) {
      const barW = Math.max(8, plotW / Math.max(points.length, 1) * 0.42);
      ctx.fillStyle = "rgba(40, 105, 143, 0.62)";
      values.forEach((value, index) => {
        const x = xFor(index, points.length, pad, plotW) - barW / 2;
        const h = (value / max) * (plotH * 0.45);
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
        drawHoverDot(ctx, x, Number(point.uv_index || 0) * 4, "#6d5bd0", state);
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
      const zoom = activity === "golf" ? 11 : 10;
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

    function labelize(value) {
      return value.replaceAll("_", " ").replace(/\\b\\w/g, (letter) => letter.toUpperCase());
    }
  </script>
</body>
</html>
"""


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/locations")
def locations() -> dict:
    return {"locations": list_known_locations()}


@app.post("/plan")
def plan(request: ActivityPlanRequest) -> dict:
    try:
        return plan_activity(
            location_query=request.location,
            target_time_text=request.time,
            activity_text=request.activity,
            window_hours=request.window_hours or 4,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unable to build weather recommendation: {}".format(exc))


@app.post("/heatmap")
def heatmap(request: HeatmapRequest) -> dict:
    try:
        return score_location_heatmap(
            target_time_text=request.time,
            activity_text=request.activity,
            window_hours=request.window_hours or 4,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unable to build heatmap: {}".format(exc))
