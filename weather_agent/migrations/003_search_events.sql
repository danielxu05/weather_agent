CREATE TABLE IF NOT EXISTS search_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  destination_id UUID REFERENCES destinations(id) ON DELETE SET NULL,
  raw_destination TEXT NOT NULL,
  normalized_destination TEXT,
  activity_type TEXT,
  requested_start TIMESTAMP,
  requested_end TIMESTAMP,
  window_hours INTEGER,
  endpoint TEXT,
  destination_cache_hit BOOLEAN,
  weather_cache_hit BOOLEAN,
  decision TEXT,
  score INTEGER,
  success BOOLEAN NOT NULL DEFAULT TRUE,
  error_message TEXT,
  duration_ms INTEGER,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_search_events_created_at
ON search_events (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_search_events_destination_id
ON search_events (destination_id);

CREATE INDEX IF NOT EXISTS idx_search_events_activity_type
ON search_events (activity_type);

CREATE INDEX IF NOT EXISTS idx_search_events_normalized_destination
ON search_events (normalized_destination);
