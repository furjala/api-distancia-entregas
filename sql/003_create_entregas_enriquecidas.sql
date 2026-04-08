CREATE SCHEMA IF NOT EXISTS `pulse-462923.analytics`;

CREATE TABLE IF NOT EXISTS `pulse-462923.analytics.entregas_enriquecidas` (
  order_id STRING NOT NULL,
  order_code STRING,
  store_code STRING NOT NULL,
  order_created_at TIMESTAMP,
  shift STRING,
  customer_name STRING,
  source_comments STRING,
  raw_address STRING,
  resolved_address STRING,
  normalized_address STRING,
  address_source STRING,
  requires_review BOOL NOT NULL,
  review_reason STRING,
  distance_km FLOAT64,
  duration_minutes FLOAT64,
  route_source STRING,
  route_status STRING,
  cache_key STRING,
  processed_at TIMESTAMP NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
PARTITION BY DATE(processed_at)
CLUSTER BY store_code, shift, route_status;
