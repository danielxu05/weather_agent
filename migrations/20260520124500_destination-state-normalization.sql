UPDATE destinations
SET state = CASE
  WHEN lower(trim(region)) = 'washington' THEN 'WA'
  WHEN lower(trim(region)) = 'california' THEN 'CA'
  WHEN lower(trim(region)) = 'oregon' THEN 'OR'
  ELSE state
END
WHERE state IS NULL
  AND lower(trim(COALESCE(region, ''))) IN ('washington', 'california', 'oregon');
