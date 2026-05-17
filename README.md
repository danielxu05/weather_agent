# Outdoor Weather Agent MVP

Decision-focused weather recommendations for Seattle-area hiking and golf.

## What is implemented

- Curated location resolver for major Seattle trails and golf courses.
- Weather aggregation with keyless Open-Meteo forecasts.
- Optional OpenWeather enrichment via `OPENWEATHER_API_KEY`.
- NOAA active alert lookup via weather.gov.
- Golf and hiking scoring engines with risks, best window, and `GO` / `NOT IDEAL` / `AVOID`.
- Optional OpenAI Responses API recommendation generation via `OPENAI_API_KEY`.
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

## Run the CLI

```powershell
python -m weather_agent --location "Chambers Bay" --time "tomorrow morning" --activity golf
python -m weather_agent --locations
```
