CREATE SCHEMA IF NOT EXISTS `pulse-462923.analytics`;

CREATE TABLE IF NOT EXISTS `pulse-462923.analytics.route_cache` (
  cache_key STRING NOT NULL,
  location_code STRING NOT NULL,
  destination_address STRING NOT NULL,
  normalized_destination_address STRING NOT NULL,
  distance_km FLOAT64 NOT NULL,
  duration_minutes INT64 NOT NULL,
  api_status STRING NOT NULL,
  source STRING NOT NULL,
  computed_at TIMESTAMP NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
PARTITION BY DATE(computed_at)
CLUSTER BY location_code, normalized_destination_address;
