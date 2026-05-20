# Outdoor Weather Agent MVP

Decision-focused weather recommendations for Seattle-area hiking and golf.

## What is implemented

- Curated location resolver for major Seattle trails and golf courses.
- Weather aggregation with keyless Open-Meteo forecasts.
- Optional OpenWeather enrichment via `OPENWEATHER_API_KEY`.
- NOAA active alert lookup via weather.gov.
- Golf and hiking scoring engines with risks, best window, and `GO` / `NOT IDEAL` / `AVOID`.
- Optional OpenAI Responses API recommendation generation via `OPENAI_API_KEY`.
- Optional destination-first PostgreSQL/InsForge weather cache via `DATABASE_URL`.
- FastAPI backend and CLI.

## Setup

```powershell
conda create -p .venv python=3.12 -y
conda activate .\.venv
python -m pip install -r requirements.txt
```

Optional API keys:

```powershell
$env:OPENAI_API_KEY="..."
$env:OPENAI_MODEL="gpt-5.4-mini"
$env:OPENWEATHER_API_KEY="..."
$env:DATABASE_URL="postgresql://..."
```

## Run the API

```powershell
python -m uvicorn weather_agent.app:app --reload
```

Open `http://127.0.0.1:8000/docs`.

Example request:

```json
{
  "location": "Mount Si",
  "time": "Saturday 7am",
  "activity": "hiking",
  "window_hours": 4
}
```

Deployment-style forecast endpoint:

```http
POST /api/forecast
```

```json
{
  "destination": "Yosemite National Park",
  "activityType": "hiking",
  "startTime": "2026-05-23T08:00:00-07:00",
  "endTime": "2026-05-23T14:00:00-07:00"
}
```

## Destination Cache

If `DATABASE_URL` is set, the app creates and uses:

- `destinations`
- `weather_cache`

Initialize the schema:

```powershell
python -m weather_agent.deploy init-db
```

Seed common outdoor destinations:

```powershell
python -m weather_agent.deploy seed-cache
```

Without `DATABASE_URL`, the app still works locally and skips cache writes.

## Run the CLI

```powershell
python -m weather_agent --location "Chambers Bay" --time "tomorrow morning" --activity golf
python -m weather_agent --locations
```
