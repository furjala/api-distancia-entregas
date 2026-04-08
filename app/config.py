from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    gcp_project_id: str
    source_orders_table: str
    source_employees_table: str
    destination_table: str
    route_cache_table: str
    store_locations_table: str
    google_maps_api_key_secret: str
    target_location_code: str | None
    start_date: str | None
    end_date: str | None
    lookback_hours: int
    max_orders_per_run: int
    comments_lookback_days: int
    requests_per_second: float
    routes_timeout_seconds: int
    log_level: str


def load_settings() -> Settings:
    return Settings(
        gcp_project_id=os.environ["GCP_PROJECT_ID"],
        source_orders_table=os.getenv("SOURCE_ORDERS_TABLE", "pulse-462923.dados_pos.Orders"),
        source_employees_table=os.getenv("SOURCE_EMPLOYEES_TABLE", "pulse-462923.dados_pos.Employees"),
        destination_table=os.getenv("DESTINATION_TABLE", "pulse-462923.analytics.entregas_enriquecidas"),
        route_cache_table=os.getenv("ROUTE_CACHE_TABLE", "pulse-462923.analytics.route_cache"),
        store_locations_table=os.getenv("STORE_LOCATIONS_TABLE", "pulse-462923.analytics.store_locations"),
        google_maps_api_key_secret=os.environ["GOOGLE_MAPS_API_KEY_SECRET"],
        target_location_code=os.getenv("TARGET_LOCATION_CODE") or None,
        start_date=os.getenv("START_DATE") or None,
        end_date=os.getenv("END_DATE") or None,
        lookback_hours=int(os.getenv("LOOKBACK_HOURS", "72")),
        max_orders_per_run=int(os.getenv("MAX_ORDERS_PER_RUN", "1000")),
        comments_lookback_days=int(os.getenv("COMMENTS_LOOKBACK_DAYS", "30")),
        requests_per_second=float(os.getenv("REQUESTS_PER_SECOND", "4")),
        routes_timeout_seconds=int(os.getenv("ROUTES_TIMEOUT_SECONDS", "30")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
