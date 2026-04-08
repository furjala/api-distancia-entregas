from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from google.cloud import bigquery


def get_client(project_id: str) -> bigquery.Client:
    return bigquery.Client(project=project_id)


def fetch_orders(
    client: bigquery.Client,
    source_table: str,
    lookback_hours: int,
    max_orders: int,
) -> list[dict[str, Any]]:
    table = client.get_table(source_table)
    available_fields = {field.name for field in table.schema}
    timestamp_candidates = ["created_at", "order_created_at", "order_date", "dt_created"]
    existing_timestamp_fields = [field for field in timestamp_candidates if field in available_fields]

    where_clause = ""
    if existing_timestamp_fields:
        coalesce_parts = ",\n      ".join(f"SAFE_CAST({field} AS TIMESTAMP)" for field in existing_timestamp_fields)
        where_clause = f"""
        WHERE COALESCE(
          {coalesce_parts}
        ) >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL @lookback_hours HOUR)
        """

    query = f"""
    SELECT *
    FROM `{source_table}`
    {where_clause}
    LIMIT @max_orders
    """
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("lookback_hours", "INT64", lookback_hours),
            bigquery.ScalarQueryParameter("max_orders", "INT64", max_orders),
        ]
    )
    rows = client.query(query, job_config=job_config).result()
    return [dict(row.items()) for row in rows]


def fetch_store_locations(client: bigquery.Client, table_name: str) -> dict[str, dict[str, Any]]:
    rows = client.query(
        f"""
        SELECT *
        FROM `{table_name}`
        WHERE active = TRUE
        """
    ).result()
    return {row["store_code"]: dict(row.items()) for row in rows}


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
    return {row["cache_key"]: dict(row.items()) for row in rows}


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
      ON T.order_id = S.order_id
    WHEN MATCHED THEN UPDATE SET
      order_code = S.order_code,
      store_code = S.store_code,
      order_created_at = S.order_created_at,
      shift = S.shift,
      customer_name = S.customer_name,
      source_comments = S.source_comments,
      raw_address = S.raw_address,
      resolved_address = S.resolved_address,
      normalized_address = S.normalized_address,
      address_source = S.address_source,
      requires_review = S.requires_review,
      review_reason = S.review_reason,
      distance_km = S.distance_km,
      duration_minutes = S.duration_minutes,
      route_source = S.route_source,
      route_status = S.route_status,
      cache_key = S.cache_key,
      processed_at = S.processed_at,
      updated_at = CURRENT_TIMESTAMP()
    WHEN NOT MATCHED THEN INSERT (
      order_id, order_code, store_code, order_created_at, shift, customer_name, source_comments,
      raw_address, resolved_address, normalized_address, address_source, requires_review, review_reason,
      distance_km, duration_minutes, route_source, route_status, cache_key, processed_at, created_at, updated_at
    ) VALUES (
      S.order_id, S.order_code, S.store_code, S.order_created_at, S.shift, S.customer_name, S.source_comments,
      S.raw_address, S.resolved_address, S.normalized_address, S.address_source, S.requires_review, S.review_reason,
      S.distance_km, S.duration_minutes, S.route_source, S.route_status, S.cache_key, S.processed_at, CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP()
    )
    """
    client.query(merge_sql).result()
    client.delete_table(temp_table, not_found_ok=True)
