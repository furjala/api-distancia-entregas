from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from google.cloud import bigquery


def get_client(project_id: str) -> bigquery.Client:
    return bigquery.Client(project=project_id)


def fetch_orders(
    client: bigquery.Client,
    source_table: str,
    start_date: str | None,
    end_date: str | None,
    lookback_hours: int,
    max_orders: int,
    target_location_code: str | None,
) -> list[dict[str, Any]]:
    filters = ["Driver_ID IS NOT NULL"]
    parameters: list[bigquery.ScalarQueryParameter] = [
        bigquery.ScalarQueryParameter("max_orders", "INT64", max_orders),
        bigquery.ScalarQueryParameter("lookback_hours", "INT64", lookback_hours),
    ]

    if target_location_code:
        filters.append("Location_Code = @target_location_code")
        parameters.append(bigquery.ScalarQueryParameter("target_location_code", "STRING", target_location_code))

    if start_date and end_date:
        filters.append("DATE(Order_Date) BETWEEN @start_date AND @end_date")
        parameters.append(bigquery.ScalarQueryParameter("start_date", "DATE", start_date))
        parameters.append(bigquery.ScalarQueryParameter("end_date", "DATE", end_date))
    else:
        filters.append("TIMESTAMP(Order_Date) >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL @lookback_hours HOUR)")

    query = f"""
    SELECT
      Location_Code,
      Order_Date,
      OrderPhoneNumber,
      Order_Number,
      Driver_ID,
      Customer_Name,
      OrderRunStopCount,
      Actual_Order_Date,
      OrderStreetNumber,
      OrderStreetName,
      OrderCityName,
      OrderPostalCode,
      OutboundDriveTimeSecs
    FROM `{source_table}`
    WHERE {" AND ".join(filters)}
    ORDER BY Order_Date ASC
    LIMIT @max_orders
    """
    job_config = bigquery.QueryJobConfig(query_parameters=parameters)
    rows = client.query(query, job_config=job_config).result()
    return [dict(row.items()) for row in rows]


def fetch_comments_for_orders(
    client: bigquery.Client,
    source_table: str,
    location_code: str,
    order_numbers: list[str],
    comments_lookback_days: int,
) -> dict[str, str]:
    if not order_numbers:
        return {}

    query = f"""
    SELECT
      CAST(Order_Number AS INT64) AS Order_Number,
      ANY_VALUE(Comments) AS Comments
    FROM `{source_table}`
    WHERE Location_Code = @location_code
      AND CAST(Order_Number AS INT64) IN UNNEST(@order_numbers)
      AND DATE(Actual_Order_Date) >= DATE_SUB(CURRENT_DATE(), INTERVAL @comments_lookback_days DAY)
    GROUP BY Order_Number
    """
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("location_code", "STRING", location_code),
            bigquery.ArrayQueryParameter("order_numbers", "INT64", [int(num) for num in order_numbers if str(num).isdigit()]),
            bigquery.ScalarQueryParameter("comments_lookback_days", "INT64", comments_lookback_days),
        ]
    )
    rows = client.query(query, job_config=job_config).result()
    return {str(row["Order_Number"]): str(row["Comments"] or "") for row in rows}


def fetch_store_locations(client: bigquery.Client, table_name: str) -> dict[str, dict[str, Any]]:
    rows = client.query(
        f"""
        SELECT *
        FROM `{table_name}`
        WHERE active = TRUE
        """
    ).result()
    return {str(row["location_code"]): dict(row.items()) for row in rows}


def fetch_employees(client: bigquery.Client, table_name: str) -> dict[str, dict[str, Any]]:
    rows = client.query(
        f"""
        SELECT
          Employee_Code,
          Last_Name,
          First_Name,
          Middle_Name,
          Nickname
        FROM `{table_name}`
        """
    ).result()
    return {str(row["Employee_Code"]): dict(row.items()) for row in rows if row["Employee_Code"] is not None}


def fetch_route_cache(
    client: bigquery.Client,
    table_name: str,
    cache_keys: list[str],
) -> dict[str, dict[str, Any]]:
    if not cache_keys:
        return {}

    query = f"""
    SELECT *
    FROM `{table_name}`
    WHERE cache_key IN UNNEST(@cache_keys)
    QUALIFY ROW_NUMBER() OVER (PARTITION BY cache_key ORDER BY computed_at DESC) = 1
    """
    job_config = bigquery.QueryJobConfig(
        query_parameters=[bigquery.ArrayQueryParameter("cache_keys", "STRING", cache_keys)]
    )
    rows = client.query(query, job_config=job_config).result()
    return {str(row["cache_key"]): dict(row.items()) for row in rows}


def upsert_route_cache(client: bigquery.Client, table_name: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return

    errors = client.insert_rows_json(table_name, rows)
    if errors:
        raise RuntimeError(f"BigQuery insert_rows_json errors for route cache: {errors}")


def merge_enriched_orders(client: bigquery.Client, destination_table: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return

    temp_table = f"{destination_table}_staging_{int(datetime.now(timezone.utc).timestamp())}"
    load_job = client.load_table_from_json(rows, temp_table)
    load_job.result()

    merge_sql = f"""
    MERGE `{destination_table}` T
    USING `{temp_table}` S
      ON T.order_number = S.order_number
     AND T.location_code = S.location_code
    WHEN MATCHED THEN UPDATE SET
      localstore = S.localstore,
      order_date = S.order_date,
      order_phone_number = S.order_phone_number,
      driver_id = S.driver_id,
      customer_name = S.customer_name,
      order_run_stop_count = S.order_run_stop_count,
      actual_order_date = S.actual_order_date,
      order_street_number = S.order_street_number,
      order_street_name = S.order_street_name,
      order_city_name = S.order_city_name,
      order_postal_code = S.order_postal_code,
      mounted_address = S.mounted_address,
      final_address = S.final_address,
      normalized_final_address = S.normalized_final_address,
      address_source = S.address_source,
      comments = S.comments,
      comments_lookup_performed = S.comments_lookup_performed,
      comments_lookup_hit = S.comments_lookup_hit,
      outbound_drive_time_minutes = S.outbound_drive_time_minutes,
      run_time_somente_ida_minutes = S.run_time_somente_ida_minutes,
      google_maps_time_minutes = S.google_maps_time_minutes,
      distance_km = S.distance_km,
      distance_label = S.distance_label,
      route_status = S.route_status,
      route_source = S.route_source,
      cache_key = S.cache_key,
      specialist_name = S.specialist_name,
      specialist_nickname = S.specialist_nickname,
      company_name = S.company_name,
      hora = S.hora,
      turno = S.turno,
      semana = S.semana,
      dia_semana = S.dia_semana,
      metric_y = S.metric_y,
      faixa_ate_5km = S.faixa_ate_5km,
      faixa_5_a_7km = S.faixa_5_a_7km,
      faixa_7_a_10km = S.faixa_7_a_10km,
      grupo_total_ate_5km = S.grupo_total_ate_5km,
      grupo_ate_10 = S.grupo_ate_10,
      grupo_maior_10 = S.grupo_maior_10,
      grupo_total_5_a_7km = S.grupo_total_5_a_7km,
      grupo_total_7_a_10km = S.grupo_total_7_a_10km,
      processed_at = S.processed_at,
      updated_at = CURRENT_TIMESTAMP()
    WHEN NOT MATCHED THEN INSERT (
      location_code, localstore, order_date, order_phone_number, order_number, driver_id, customer_name,
      order_run_stop_count, actual_order_date, order_street_number, order_street_name,
      order_city_name, order_postal_code, mounted_address, final_address, normalized_final_address,
      address_source, comments, comments_lookup_performed, comments_lookup_hit,
      outbound_drive_time_minutes, run_time_somente_ida_minutes, google_maps_time_minutes, distance_km, distance_label,
      route_status, route_source, cache_key, specialist_name, specialist_nickname, company_name,
      hora, turno, semana, dia_semana, metric_y, faixa_ate_5km, faixa_5_a_7km, faixa_7_a_10km,
      grupo_total_ate_5km, grupo_ate_10, grupo_maior_10, grupo_total_5_a_7km, grupo_total_7_a_10km,
      processed_at, created_at, updated_at
    ) VALUES (
      S.location_code, S.localstore, S.order_date, S.order_phone_number, S.order_number, S.driver_id, S.customer_name,
      S.order_run_stop_count, S.actual_order_date, S.order_street_number, S.order_street_name,
      S.order_city_name, S.order_postal_code, S.mounted_address, S.final_address, S.normalized_final_address,
      S.address_source, S.comments, S.comments_lookup_performed, S.comments_lookup_hit,
      S.outbound_drive_time_minutes, S.run_time_somente_ida_minutes, S.google_maps_time_minutes, S.distance_km, S.distance_label,
      S.route_status, S.route_source, S.cache_key, S.specialist_name, S.specialist_nickname, S.company_name,
      S.hora, S.turno, S.semana, S.dia_semana, S.metric_y, S.faixa_ate_5km, S.faixa_5_a_7km, S.faixa_7_a_10km,
      S.grupo_total_ate_5km, S.grupo_ate_10, S.grupo_maior_10, S.grupo_total_5_a_7km, S.grupo_total_7_a_10km,
      S.processed_at, CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP()
    )
    """
    client.query(merge_sql).result()
    client.delete_table(temp_table, not_found_ok=True)
