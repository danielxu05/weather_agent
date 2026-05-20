ALTER TABLE destinations
ADD COLUMN IF NOT EXISTS city TEXT;

ALTER TABLE destinations
ADD COLUMN IF NOT EXISTS state TEXT;

UPDATE destinations
SET
  city = COALESCE(
    city,
    CASE
      WHEN region LIKE '%, %' THEN trim(split_part(region, ',', 1))
      ELSE NULL
    END
  ),
  state = COALESCE(
    state,
    CASE
      WHEN region LIKE '%, %' THEN trim(split_part(region, ',', 2))
      WHEN length(trim(COALESCE(region, ''))) BETWEEN 2 AND 3 THEN trim(region)
      ELSE NULL
    END
  )
WHERE city IS NULL OR state IS NULL;

CREATE INDEX IF NOT EXISTS idx_destinations_city_state
ON destinations (city, state);
