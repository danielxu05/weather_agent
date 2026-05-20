CREATE INDEX IF NOT EXISTS idx_destinations_place_type
ON destinations (place_type);

CREATE UNIQUE INDEX IF NOT EXISTS uniq_destinations_provider_place_id
ON destinations (provider_place_id)
WHERE provider_place_id IS NOT NULL;
