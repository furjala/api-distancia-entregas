CREATE SCHEMA IF NOT EXISTS `pulse-462923.analytics`;

CREATE OR REPLACE VIEW `pulse-462923.analytics.vw_entregas_enriquecidas_looker` AS
SELECT
  order_date,
  order_phone_number,
  order_number,
  driver_id,
  customer_name,
  order_run_stop_count,
  actual_order_date,
  mounted_address,
  final_address,
  CASE
    WHEN distance_km IS NOT NULL THEN CAST(distance_km AS STRING)
    ELSE distance_label
  END AS distancia_planilha,
  route_status AS status_planilha,
  outbound_drive_time_minutes AS run_time_bigquery,
  run_time_somente_ida_minutes AS run_time_somente_ida,
  google_maps_time_minutes AS tempo_google_maps,
  specialist_name,
  company_name,
  hora,
  turno,
  semana,
  dia_semana,
  metric_y,
  faixa_ate_5km,
  faixa_5_a_7km,
  faixa_7_a_10km,
  grupo_total_ate_5km,
  grupo_ate_10,
  grupo_maior_10,
  grupo_total_5_a_7km,
  grupo_total_7_a_10km,
  localstore,
  location_code,
  comments,
  normalized_final_address,
  route_source,
  cache_key,
  processed_at
FROM `pulse-462923.analytics.entregas_enriquecidas`;
