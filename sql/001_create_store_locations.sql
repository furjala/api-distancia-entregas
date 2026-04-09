CREATE SCHEMA IF NOT EXISTS `pulse-462923.analytics`;

CREATE TABLE IF NOT EXISTS `pulse-462923.analytics.store_locations` (
  location_code STRING NOT NULL,
  store_name STRING,
  store_address STRING,
  normalized_address STRING,
  latitude FLOAT64 NOT NULL,
  longitude FLOAT64 NOT NULL,
  active BOOL NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
CLUSTER BY location_code;
