# Deploy Task Plan — Weather Agent MVP v0.1

## Goal

Deploy the current MVP as a publicly accessible version and connect it to InsForge + Vercel with a destination-first weather cache.

This milestone is **deployment-focused only**. Do not add user registration, saved trips, email alerts, payment, ads, or dashboards in this version.

## Success Criteria

A user can open the deployed URL, enter a destination, activity, and time, then receive a weather-based outdoor decision within 30 seconds.

A successful deployment means:

- The app is accessible from a Vercel production URL.
- InsForge backend/database is connected.
- Destination-first cache is working.
- Weather API keys are server-side only.
- A repeated query for the same destination is served faster from cache.
- Basic logging is available for debugging production issues.
- Mobile layout is usable.

---

## Version Scope

### Include in v0.1

- Vercel production deployment
- InsForge backend/database connection
- Production environment variables
- Destination table
- Weather cache table
- Cache read/write logic
- Cache seeding for common outdoor destinations
- Basic production error handling
- Basic usage/log visibility

### Exclude from v0.1

- User login
- Save this trip
- Email reminders
- Feedback emails
- Payment
- Ads dashboard
- User dashboard
- Admin dashboard
- Complex personalization

---

## Architecture

```text
User
  ↓
Frontend app on Vercel
  ↓
Server/API routes
  ↓
InsForge backend/database
  ↓
Destination cache + weather cache
  ↓
Weather providers
```

The app should be **destination-first**:

```text
User enters destination name
  ↓
Normalize destination
  ↓
Find or create destination record
  ↓
Use destination_id as weather cache key
  ↓
Return forecast + risk recommendation
```

Latitude and longitude are still stored, but they are properties of a destination, not the primary user-facing cache key.

---

## Task Checklist

## 1. Prepare Deployment Branch

- [ ] Create deployment branch.

```bash
git checkout -b deploy/v0.1-public
```

- [ ] Confirm the app runs locally.

```bash
npm install
npm run dev
```

- [ ] Confirm production build works locally.

```bash
npm run build
```

- [ ] Fix all build errors before connecting to Vercel.

---

## 2. Environment Variables

Create a clean list of required variables.

### Required Server-Side Variables

```env
INSFORGE_API_URL=
INSFORGE_API_KEY=
DATABASE_URL=
WEATHER_API_KEY=
OPEN_METEO_BASE_URL=https://api.open-meteo.com/v1
GEOCODING_API_KEY=
APP_BASE_URL=
NODE_ENV=production
```

### Optional Variables

```env
LOG_LEVEL=info
CACHE_SEED_ENABLED=true
CACHE_DEFAULT_TTL_MINUTES=60
```

### Rules

- [ ] Do not expose secret keys to the browser.
- [ ] Do not prefix secret keys with `NEXT_PUBLIC_`, `VITE_`, or `PUBLIC_`.
- [ ] Keep local secrets in `.env.local`.
- [ ] Add `.env.local` to `.gitignore`.
- [ ] Configure Vercel variables separately for Production and Preview.
- [ ] Confirm production deployment uses production values, not local or staging values.

---

## 3. Connect InsForge

- [ ] Create or confirm InsForge project.
- [ ] Create production database.
- [ ] Generate server-side API key.
- [ ] Add InsForge connection values to local `.env.local`.
- [ ] Add InsForge connection values to Vercel Production environment.
- [ ] Test a simple database read/write locally.
- [ ] Test a simple database read/write from deployed environment after Vercel deployment.

---

## 4. Destination-First Cache Schema

## 4.1 Create `destinations` Table

Purpose: store canonical destination records created from user-entered place names.

```sql
CREATE TABLE IF NOT EXISTS destinations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  input_name TEXT NOT NULL,
  normalized_name TEXT NOT NULL,
  display_name TEXT,
  place_type TEXT,
  latitude DOUBLE PRECISION NOT NULL,
  longitude DOUBLE PRECISION NOT NULL,
  country TEXT,
  region TEXT,
  timezone TEXT,
  geocoding_provider TEXT,
  provider_place_id TEXT,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_destinations_normalized_name
ON destinations (normalized_name);

CREATE INDEX IF NOT EXISTS idx_destinations_provider_place_id
ON destinations (provider_place_id);
```

## 4.2 Create `weather_cache` Table

Purpose: store raw and normalized forecast data by destination.

```sql
CREATE TABLE IF NOT EXISTS weather_cache (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  destination_id UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  forecast_start TIMESTAMP NOT NULL,
  forecast_end TIMESTAMP,
  raw_weather_json JSONB NOT NULL,
  normalized_weather_json JSONB,
  expires_at TIMESTAMP NOT NULL,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_weather_cache_destination_time
ON weather_cache (destination_id, forecast_start);

CREATE INDEX IF NOT EXISTS idx_weather_cache_expires_at
ON weather_cache (expires_at);
```

## 4.3 Optional: Create `risk_cache` Table

Purpose: cache activity-specific risk scoring separately from raw weather data.

This is optional for v0.1. If implementation time is short, calculate risk on read and skip this table.

```sql
CREATE TABLE IF NOT EXISTS risk_cache (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  destination_id UUID NOT NULL REFERENCES destinations(id) ON DELETE CASCADE,
  weather_cache_id UUID REFERENCES weather_cache(id) ON DELETE CASCADE,
  activity_type TEXT NOT NULL,
  forecast_start TIMESTAMP NOT NULL,
  risk_score INTEGER,
  risk_level TEXT,
  recommendation TEXT,
  explanation JSONB,
  expires_at TIMESTAMP NOT NULL,
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_risk_cache_destination_activity_time
ON risk_cache (destination_id, activity_type, forecast_start);
```

---

## 5. Destination Normalization

Implement a simple normalization function.

```ts
function normalizeDestinationName(input: string): string {
  return input
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}
```

MVP behavior:

- [ ] Normalize user input before lookup.
- [ ] Search `destinations.normalized_name` first.
- [ ] If not found, call geocoding provider.
- [ ] Store geocoding result as a new destination.
- [ ] Use `destination_id` for weather cache lookup.

Example aliases to handle later, not required for v0.1:

```text
Yosemite
Yosemite National Park
Yosemite CA
```

For v0.1, exact normalized matching is acceptable.

---

## 6. Weather Cache Logic

## 6.1 Cache Key

Use:

```text
destination_id + provider + forecast_start
```

If activity-specific risk is cached, use:

```text
destination_id + provider + forecast_start + activity_type
```

## 6.2 Cache Flow

```text
Request forecast
  ↓
Normalize destination name
  ↓
Find or create destination
  ↓
Check weather_cache by destination_id and forecast time
  ↓
If cache hit and not expired: return cached forecast
  ↓
If cache miss or expired: fetch provider forecast
  ↓
Store raw + normalized forecast
  ↓
Calculate risk recommendation
  ↓
Return result
```

## 6.3 TTL Rules

Implement basic TTL based on how far away the forecast time is.

```ts
function getForecastCacheTtlMinutes(hoursUntilForecast: number): number {
  if (hoursUntilForecast <= 6) return 30;
  if (hoursUntilForecast <= 24) return 60;
  if (hoursUntilForecast <= 72) return 180;
  if (hoursUntilForecast <= 168) return 720;
  return 1440;
}
```

Checklist:

- [ ] Cache miss fetches weather provider.
- [ ] Cache hit avoids weather provider call.
- [ ] Expired cache refreshes forecast.
- [ ] Failed provider request returns a user-friendly error.
- [ ] Failed cache write does not crash the user request.

---

## 7. Seed Cache Data

Seed only a practical first batch of outdoor destinations.

## 7.1 Initial Destination Seed List

```text
Yosemite National Park
Lake Tahoe
Mission Peak
Mount Tamalpais
Point Reyes National Seashore
Half Moon Bay
Big Sur
Joshua Tree National Park
Zion National Park
Grand Canyon National Park
Golden Gate Park
Muir Woods National Monument
Mount Diablo State Park
Santa Cruz
Pinnacles National Park
```

## 7.2 Seed Behavior

For each destination:

- [ ] Geocode destination.
- [ ] Store destination record.
- [ ] Fetch forecast for next 7 days.
- [ ] Store hourly forecast in `weather_cache`.
- [ ] Skip if unexpired cache already exists.
- [ ] Log failures without stopping the whole seed job.

## 7.3 Seed Command

Create a script like:

```bash
npm run seed:cache
```

Expected behavior:

```text
Seed destination records
→ Fetch weather forecast
→ Store weather cache
→ Print success/failure summary
```

---

## 8. Vercel Deployment

- [ ] Import GitHub repo into Vercel.
- [ ] Select correct framework preset.
- [ ] Set build command.

```bash
npm run build
```

- [ ] Set install command.

```bash
npm install
```

- [ ] Set production environment variables.
- [ ] Deploy Preview.
- [ ] Test Preview URL.
- [ ] Promote to Production or deploy Production directly.
- [ ] Set custom domain later if needed; not required for v0.1.

---

## 9. API Route Requirements

Forecast endpoint should support:

```http
POST /api/forecast
```

Example request:

```json
{
  "destination": "Yosemite National Park",
  "activityType": "hiking",
  "startTime": "2026-05-23T08:00:00-07:00",
  "endTime": "2026-05-23T14:00:00-07:00"
}
```

Example response:

```json
{
  "destination": {
    "id": "...",
    "displayName": "Yosemite National Park, CA",
    "latitude": 37.8651,
    "longitude": -119.5383,
    "timezone": "America/Los_Angeles"
  },
  "forecast": {
    "source": "open-meteo",
    "cached": true,
    "updatedAt": "2026-05-19T10:00:00Z"
  },
  "risk": {
    "activityType": "hiking",
    "riskScore": 42,
    "riskLevel": "medium",
    "recommendation": "Go earlier if possible. Wind risk increases in the afternoon."
  }
}
```

Checklist:

- [ ] Validate request body.
- [ ] Return 400 for missing destination or time.
- [ ] Return 500 only for unexpected server errors.
- [ ] Include `cached: true/false` in response for debugging.
- [ ] Never return secret keys or raw internal errors to the client.

---

## 10. Error Handling

User-facing errors should be simple.

Examples:

```text
We could not find that destination. Try a more specific place name.
```

```text
Weather data is temporarily unavailable. Please try again later.
```

```text
The forecast provider returned incomplete data for this destination.
```

Checklist:

- [ ] Geocoding failure has a clear message.
- [ ] Weather provider failure has a clear message.
- [ ] Database failure is logged server-side.
- [ ] User does not see stack traces.
- [ ] Client UI handles loading, success, and error states.

---

## 11. Observability

Minimum production logging:

- [ ] Forecast request started.
- [ ] Destination cache hit/miss.
- [ ] Weather cache hit/miss.
- [ ] Weather provider request duration.
- [ ] Forecast response duration.
- [ ] Provider failure.
- [ ] Database failure.

Suggested log fields:

```json
{
  "event": "forecast_request",
  "destination": "Yosemite National Park",
  "activityType": "hiking",
  "cacheHit": true,
  "durationMs": 842
}
```

Do not log:

- Full API keys
- Secret tokens
- User private data beyond what is needed for debugging

---

## 12. Manual QA Checklist

Run these after deployment.

## 12.1 Basic Flow

- [ ] Open production URL.
- [ ] Search `Yosemite National Park`.
- [ ] Search `Mission Peak`.
- [ ] Search `Half Moon Bay`.
- [ ] Confirm each returns forecast and recommendation.

## 12.2 Cache Verification

- [ ] Search `Yosemite National Park` once.
- [ ] Confirm database has destination record.
- [ ] Confirm database has weather cache record.
- [ ] Search same destination again.
- [ ] Confirm response says `cached: true`.
- [ ] Confirm second request is faster.

## 12.3 Error Flow

- [ ] Search an invalid destination.
- [ ] Confirm helpful error message.
- [ ] Temporarily simulate provider failure.
- [ ] Confirm helpful error message.
- [ ] Confirm server logs contain useful debugging info.

## 12.4 Mobile

- [ ] Test on mobile Safari.
- [ ] Test on mobile Chrome.
- [ ] Confirm form is usable.
- [ ] Confirm result card is readable.
- [ ] Confirm no horizontal scrolling.

---

## 13. Production Launch Checklist

- [ ] Production build succeeds.
- [ ] Vercel Production env vars are set.
- [ ] InsForge production database is reachable.
- [ ] Weather API works from production.
- [ ] Cache seed script completed successfully.
- [ ] Logs are visible.
- [ ] No secrets appear in browser console or network responses.
- [ ] Forecast endpoint responds within acceptable time.
- [ ] At least 10 seeded destinations work.
- [ ] Share production URL with first testers.

---

## 14. Recommended Git Commits

```bash
git add .
git commit -m "Add destination-first weather cache"
git commit -m "Connect InsForge backend"
git commit -m "Add production environment configuration"
git commit -m "Add cache seed script"
git commit -m "Prepare Vercel deployment"
```

---

## 15. Definition of Done

v0.1 deploy is done when:

- The production URL works.
- A user can complete one forecast query without help.
- Destination-first cache is working.
- Seeded destinations are already cached.
- Production errors are visible in logs.
- No login or email features are included.

The next milestone should be `v0.2-trip-save-email-loop`, but only after real users have tested v0.1.
