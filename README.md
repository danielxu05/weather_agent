# Plan With Weather

Weather-aware outdoor planning app with FastAPI, Open-Meteo, InsForge, and Vercel.

## Local Setup

Use Python 3.12. The current local workspace uses a conda-style `.venv` prefix.

```powershell
conda create -p .venv python=3.12 -y
conda activate .\.venv
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Standard Windows venv also works:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If neither command works, install Python 3.12 first or create the environment with your preferred Python manager.

## Environment

Copy the example file and fill in local secrets:

```powershell
Copy-Item .env.example .env.local
```

Required for database-backed local development:

```env
INSFORGE_API_URL=
INSFORGE_API_KEY=
```

Optional:

```env
OPENAI_API_KEY=
OPENWEATHER_API_KEY=
DESTINATION_INDEX_TTL_SECONDS=86400
ADMIN_REFRESH_TOKEN=
```

Do not commit `.env`, `.env.local`, `.insforge`, `.vercel`, or `.venv`.

## InsForge

Link a fresh clone to the existing backend:

```powershell
npx @insforge/cli login
npx @insforge/cli link --project-id 72548db6-73b5-43f7-9b7f-ba9925d14d3a
npx @insforge/cli current
```

To populate local shell env from the linked project for one session:

```powershell
$config = Get-Content .insforge\project.json | ConvertFrom-Json
$env:INSFORGE_API_URL = $config.oss_host
$env:INSFORGE_API_KEY = $config.api_key
```

Apply pending migrations:

```powershell
npx @insforge/cli db migrations up --all
```

## Run Locally

```powershell
python -m uvicorn weather_agent.app:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

Health check:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/health -UseBasicParsing
```

## Tests

```powershell
python -m pytest -q
python -m compileall weather_agent
```

## Destination Backfill

Seattle hiking/golf/tennis examples:

```powershell
python -m weather_agent.deploy backfill-golf-courses --radius-km 80
python -m weather_agent.deploy backfill-hiking-destinations --radius-km 120 --max-records 150
python -m weather_agent.deploy backfill-tennis-courts --radius-km 50
```

Bay Area examples:

```powershell
python -m weather_agent.deploy backfill-golf-courses --center-label "Bay Area" --center-lat 37.7749 --center-lon -122.4194 --default-state CA --radius-km 100
python -m weather_agent.deploy backfill-hiking-destinations --center-label "Bay Area" --center-lat 37.7749 --center-lon -122.4194 --default-state CA --radius-km 120 --max-records 250
python -m weather_agent.deploy backfill-tennis-courts --center-label "Bay Area" --center-lat 37.7749 --center-lon -122.4194 --default-state CA --radius-km 60
```

Global golf travel destinations:

```powershell
scripts/backfill_world_golf_courses.sh --dry-run
scripts/backfill_world_golf_courses.sh
```

Custom international golf center:

```powershell
python -m weather_agent.deploy backfill-golf-courses --center-label "St Andrews" --center-lat 56.3398 --center-lon -2.7967 --default-state Scotland --country GB --timezone Europe/London --radius-km 35
```

Seed the weather cache from existing destination DB records:

```powershell
python -m weather_agent.deploy seed-cache --limit 24
python -m weather_agent.deploy seed-cache --activity tennis --limit 12
```

## Destination Index

Destination prefix search uses a deploy-time static index when available. Vercel runs:

```powershell
python3 -m weather_agent.destination_search build-static-index --require-records
```

That command reads the `destinations` table and writes `.generated/destination_index.json`. At runtime, the app loads that JSON into memory and performs prefix search without querying InsForge for each suggestion request.

For local development, you can build the same static index manually:

```powershell
python -m weather_agent.destination_search build-static-index
```

If `.generated/destination_index.json` is missing, the app falls back to the old runtime behavior: load destinations from InsForge/database on startup, then cache the in-process index.

Default cache TTL:

```env
DESTINATION_INDEX_TTL_SECONDS=86400
DESTINATION_STATIC_INDEX_PATH=.generated/destination_index.json
```

Admin refresh endpoint:

```http
POST /api/destinations/refresh
X-Admin-Token: <ADMIN_REFRESH_TOKEN>
```

## Vercel

Link a fresh clone:

```powershell
npx vercel login
npx vercel link --yes --project weather-agent
```

Important Vercel environment variables:

```env
INSFORGE_API_URL=
INSFORGE_API_KEY=
DESTINATION_INDEX_TTL_SECONDS=86400
ADMIN_REFRESH_TOKEN=
```

Production URL:

```text
https://www.planwithweather.com
```
