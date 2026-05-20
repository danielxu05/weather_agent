CREATE EXTENSION IF NOT EXISTS pgcrypto;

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
  city TEXT,
  state TEXT,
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
