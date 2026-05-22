
# Outdoor Weather Agent MVP

## Vision

Build an AI-powered outdoor decision agent that helps users decide:

> “Should I go golfing / hiking at this place and time?”

Instead of being another generic weather app, the product focuses on:

- actionability
- microclimate awareness
- activity-specific recommendations
- personalized outdoor planning

Initial target market:

- Seattle / Pacific Northwest
- golfers
- hikers

---

# Problem

Weather apps provide raw forecast data:

- temperature
- rain %
- wind speed

But users actually want:

- Is this a good time to go?
- When is the best window?
- How risky is it?
- Should I reschedule?

This problem is especially painful in Seattle due to:

- rapid weather changes
- mountain microclimates
- inaccurate local forecasts
- activity-sensitive conditions

---

# MVP Goal

Deliver a minimal product that:

1. accepts a place + time + activity
2. aggregates weather data
3. generates an activity suitability score
4. returns actionable recommendations

Example:

```text
Mount Si
Saturday 7am

Hiking Score: 78/100

Best Window:
7am - 11am

Risks:
- summit wind increases after noon
- low cloud visibility
- rain likely after 1pm

Recommendation:
Start early and bring waterproof layers.
```

---

# Core MVP Features

## 1. Activity Query Input

User provides:

- location
- time
- activity type

Examples:

```text
Can I golf at Chambers Bay tomorrow morning?
```

```text
Is Mount Si good for hiking Saturday?
```

---

## 2. Location Resolver

Convert user input into coordinates.

### MVP Strategy

Use a manually curated location database.

Examples:

```python
KNOWN_LOCATIONS = {
  "mount si": {...},
  "mailbox peak": {...},
  "chambers bay": {...}
}
```

Focus only on:

- major Seattle hiking trails
- golf courses
- national parks

No need for full GIS support initially.

---

## 3. Weather Aggregation Layer

Collect forecast data from multiple APIs.

### Initial APIs

## OpenWeather

Used for:

- hourly forecast
- precipitation
- temperature
- wind

Official API:
https://openweathermap.org/api

---

## NOAA

Used for:

- alerts
- radar
- mountain weather
- severe weather risk

Official API:
https://www.weather.gov/documentation/services-web-api

---

# Activity Scoring Engine

This is the core product differentiation.

Instead of displaying weather only, generate activity-specific scores.

---

## Golf Scoring

Factors:

| Factor | Weight |
|---|---|
| Wind speed | High |
| Rain intensity | High |
| Temperature | Medium |
| Gusts | Medium |
| Ground wetness | Medium |

### Example Logic

```python
if wind_speed < 8:
    score += 25
elif wind_speed > 20:
    score -= 20
```

---

## Hiking Scoring

Factors:

| Factor | Weight |
|---|---|
| Summit wind | High |
| Visibility | High |
| Rain | High |
| Freezing level | Medium |
| Temperature | Medium |

### Example Logic

```python
if summit_wind > 30:
    score -= 35
```

---

# AI Layer

Use OpenAI Responses API.

LLM responsibilities:

- summarize conditions
- explain risks
- generate recommendations
- provide natural language reasoning

LLM should NOT calculate raw weather logic.

---

# System Architecture

```text
Frontend (Next.js)
        ↓
Backend API (FastAPI)
        ↓
Location Resolver
        ↓
Weather Aggregator
        ↓
Scoring Engine
        ↓
LLM Recommendation Generator
```

---

# Recommended Tech Stack

## Frontend

### Next.js

Reasons:

- fast iteration
- easy deployment
- mobile friendly
- SEO support

### TailwindCSS

Reasons:

- rapid UI development
- clean MVP styling

---

## Backend

### Python + FastAPI

Reasons:

- weather data handling
- geospatial libraries
- AI ecosystem compatibility

---

## Hosting

### Vercel

Frontend deployment.

### Railway / Render

Backend deployment.

---

# User Experience

The product should feel lightweight and decision-focused.

Avoid cluttered weather dashboards.

### Ideal Homepage

```text
Where are you going?
What activity?
What time?
```

Then return:

```text
GO
NOT IDEAL
AVOID
```

with reasoning.

---

# Example API Response

```json
{
  "activity": "hiking",
  "location": "Mount Si",
  "score": 78,
  "best_window": "7am - 11am",
  "risks": [
    "high summit wind after noon",
    "low cloud visibility"
  ],
  "recommendation": "Start early and bring waterproof layers."
}
```

---

# MVP Scope Constraints

## DO NOT BUILD YET

Avoid:

- social features
- maps
- route planning
- Apple Watch support
- AI memory
- community feeds
- complex personalization
- image uploads

Focus only on:

> accurate outdoor decisions

---

# MVP Timeline

## Week 1

### Deliverables

- project setup
- OpenWeather integration
- location resolver
- simple scoring engine

---

## Week 2

### Deliverables

- OpenAI integration
- hiking scoring
- golf scoring
- recommendation generation

---

## Week 3

### Deliverables

- NOAA integration
- weather consensus logic
- Seattle location database

---

## Week 4

### Deliverables

- responsive frontend
- beta deployment
- user testing
- feedback collection

---

# Success Metrics

Primary metric:

> Did the user change their outdoor plan because of the agent?

Examples:

- rescheduled tee time
- left earlier for hike
- avoided bad weather window

Secondary metrics:

- repeat usage
- saved locations
- forecast trust score

---

# Long-Term Vision

## Phase 2

### Personalized Outdoor Profiles

Examples:

- dislikes wind
- tolerates drizzle
- cold sensitive
- visibility focused

---

## Phase 3

### Microclimate Learning

Agent learns:

- local trail behavior
- regional weather patterns
- course-specific wind effects

---

## Phase 4

### Autonomous Outdoor Planning Agent

Examples:

```text
This weekend:
Saturday morning is best for hiking.
Sunday afternoon is best for golf.
Avoid Rainier due to visibility risk.
```

---

# Product Positioning

Not:

```text
Weather App
```

Instead:

```text
Outdoor Decision Copilot
```

or

```text
AI Outdoor Planning Agent
```

