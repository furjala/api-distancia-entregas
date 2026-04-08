from __future__ import annotations

import logging

from app.bigquery_client import get_client
from app.config import load_settings
from app.logging_utils import configure_logging, get_logger, log_with_fields
from app.pipeline import run_pipeline
from app.routes_client import RateLimiter, RoutesClient
from app.secret_manager import get_secret_value


def main() -> None:
    settings = load_settings()
    configure_logging(settings.log_level)
    logger = get_logger("delivery-distance-job")

    log_with_fields(
        logger,
        logging.INFO,
        "Job started",
        project_id=settings.gcp_project_id,
        source_orders_table=settings.source_orders_table,
        destination_table=settings.destination_table,
    )

    api_key = get_secret_value(settings.gcp_project_id, settings.google_maps_api_key_secret)
    bq_client = get_client(settings.gcp_project_id)
    routes_client = RoutesClient(
        api_key=api_key,
        timeout_seconds=settings.routes_timeout_seconds,
        rate_limiter=RateLimiter(settings.requests_per_second),
        logger=logger,
    )

    counters = run_pipeline(settings=settings, bq_client=bq_client, routes_client=routes_client, logger=logger)

    log_with_fields(logger, logging.INFO, "Job finished", **counters)


if __name__ == "__main__":
    main()
