CREATE SCHEMA IF NOT EXISTS `pulse-462923.analytics`;

CREATE TABLE IF NOT EXISTS `pulse-462923.analytics.route_cache` (
  cache_key STRING NOT NULL,
  store_code STRING NOT NULL,
  origin_latitude FLOAT64 NOT NULL,
  origin_longitude FLOAT64 NOT NULL,
  destination_address STRING NOT NULL,
  normalized_destination_address STRING NOT NULL,
  destination_latitude FLOAT64,
  destination_longitude FLOAT64,
  distance_km FLOAT64,
  duration_minutes FLOAT64,
  api_status STRING NOT NULL,
  source STRING NOT NULL,
  computed_at TIMESTAMP NOT NULL,
  expires_at TIMESTAMP,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
PARTITION BY DATE(computed_at)
CLUSTER BY store_code, normalized_destination_address;
