from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from dateutil import parser

from app.addressing import compose_address, determine_shift, resolve_delivery_address
from app.bigquery_client import (
    fetch_orders,
    fetch_route_cache,
    fetch_store_locations,
    merge_enriched_orders,
    upsert_route_cache,
)
from app.config import Settings
from app.logging_utils import log_with_fields
from app.routes_client import RouteResult, RoutesClient


ORDER_ID_FIELDS = ["order_id", "id", "code", "order_code"]
ORDER_CODE_FIELDS = ["order_code", "code", "external_id"]
STORE_CODE_FIELDS = ["store_code", "store_id", "branch_code", "restaurant_code"]
COMMENTS_FIELDS = ["comments", "comment", "observation", "notes"]
CUSTOMER_NAME_FIELDS = ["customer_name", "customer", "client_name", "name"]
TIMESTAMP_FIELDS = ["created_at", "order_created_at", "order_date", "dt_created"]

ADDRESS_FIELD_CANDIDATES = [
    "address",
    "street",
    "address_line",
    "logradouro",
    "delivery_address",
]
NUMBER_FIELD_CANDIDATES = ["number", "street_number", "numero"]
DISTRICT_FIELD_CANDIDATES = ["district", "neighborhood", "bairro"]
CITY_FIELD_CANDIDATES = ["city", "cidade"]
STATE_FIELD_CANDIDATES = ["state", "uf", "estado"]
ZIP_FIELD_CANDIDATES = ["zip_code", "zipcode", "postal_code", "cep"]
COMPLEMENT_FIELD_CANDIDATES = ["complement", "address2", "complemento"]


def run_pipeline(
    settings: Settings,
    bq_client: Any,
    routes_client: RoutesClient,
    logger: logging.Logger,
) -> dict[str, int]:
    orders = fetch_orders(
        client=bq_client,
        source_table=settings.source_orders_table,
        lookback_hours=settings.lookback_hours,
        max_orders=settings.max_orders_per_run,
    )
    stores = fetch_store_locations(bq_client, settings.store_locations_table)

    log_with_fields(logger, logging.INFO, "Orders loaded", orders_count=len(orders), stores_count=len(stores))

    prepared: list[dict[str, Any]] = []
    cache_candidates: list[str] = []

    for order in orders:
        store_code = _first_value(order, STORE_CODE_FIELDS)
        order_id = str(_first_value(order, ORDER_ID_FIELDS) or "")
        order_code = _first_value(order, ORDER_CODE_FIELDS)
        comments = _first_value(order, COMMENTS_FIELDS)
        customer_name = _first_value(order, CUSTOMER_NAME_FIELDS)
        order_created_at = _parse_timestamp(_first_value(order, TIMESTAMP_FIELDS))

        if not store_code:
            prepared.append(
                _build_review_row(
                    order_id=order_id,
                    order_code=order_code,
                    store_code="SEM_LOJA",
                    order_created_at=order_created_at,
                    customer_name=customer_name,
                    comments=comments,
                    raw_address="",
                    review_reason="Pedido sem store_code",
                )
            )
            continue

        store = stores.get(str(store_code))
        if not store:
            prepared.append(
                _build_review_row(
                    order_id=order_id,
                    order_code=order_code,
                    store_code=str(store_code),
                    order_created_at=order_created_at,
                    customer_name=customer_name,
                    comments=comments,
                    raw_address="",
                    review_reason="Loja nao encontrada em store_locations",
                )
            )
            continue

        raw_address = compose_address(
            [
                _first_value(order, ADDRESS_FIELD_CANDIDATES),
                _first_value(order, NUMBER_FIELD_CANDIDATES),
                _first_value(order, COMPLEMENT_FIELD_CANDIDATES),
                _first_value(order, DISTRICT_FIELD_CANDIDATES),
                _first_value(order, CITY_FIELD_CANDIDATES),
                _first_value(order, STATE_FIELD_CANDIDATES),
                _first_value(order, ZIP_FIELD_CANDIDATES),
            ]
        )

        resolved = resolve_delivery_address(
            order_address=raw_address,
            store_address=store.get("formatted_address", ""),
            comments=comments,
        )

        cache_key = f"{store_code}::{resolved.normalized_address}" if not resolved.requires_review else None
        if cache_key:
            cache_candidates.append(cache_key)

        prepared.append(
            {
                "order_id": order_id,
                "order_code": str(order_code) if order_code is not None else None,
                "store_code": str(store_code),
                "store": store,
                "order_created_at": order_created_at,
                "shift": determine_shift(order_created_at),
                "customer_name": str(customer_name) if customer_name is not None else None,
                "source_comments": str(comments) if comments is not None else None,
                "raw_address": raw_address,
                "resolved_address": resolved.resolved_address,
                "normalized_address": resolved.normalized_address,
                "address_source": resolved.source,
                "requires_review": resolved.requires_review,
                "review_reason": resolved.review_reason,
                "cache_key": cache_key,
            }
        )

    cached_routes = fetch_route_cache(bq_client, settings.route_cache_table, cache_candidates)
    cache_rows_to_insert: list[dict[str, Any]] = []
    enriched_rows: list[dict[str, Any]] = []
    counters = {
        "orders_seen": len(orders),
        "cache_hits": 0,
        "api_calls": 0,
        "review_only": 0,
        "errors": 0,
    }

    for item in prepared:
        if item["requires_review"]:
            counters["review_only"] += 1
            enriched_rows.append(_enriched_row(item, route=None, route_source="skipped"))
            continue

        cache_key = item["cache_key"]
        if cache_key in cached_routes:
            counters["cache_hits"] += 1
            cached = cached_routes[cache_key]
            route = RouteResult(
                distance_km=cached.get("distance_km"),
                duration_minutes=cached.get("duration_minutes"),
                status=cached.get("api_status", "CACHE"),
                raw_response=cached,
            )
            enriched_rows.append(_enriched_row(item, route=route, route_source="cache"))
            continue

        try:
            counters["api_calls"] += 1
            route = routes_client.compute_route(
                origin_lat=float(item["store"]["latitude"]),
                origin_lng=float(item["store"]["longitude"]),
                destination_address=item["resolved_address"],
            )
            cache_rows_to_insert.append(
                {
                    "cache_key": cache_key,
                    "store_code": item["store_code"],
                    "origin_latitude": float(item["store"]["latitude"]),
                    "origin_longitude": float(item["store"]["longitude"]),
                    "destination_address": item["resolved_address"],
                    "normalized_destination_address": item["normalized_address"],
                    "destination_latitude": _dig(item=route.raw_response, keys=["destination", "location", "latLng", "latitude"]),
                    "destination_longitude": _dig(item=route.raw_response, keys=["destination", "location", "latLng", "longitude"]),
                    "distance_km": route.distance_km,
                    "duration_minutes": route.duration_minutes,
                    "api_status": route.status,
                    "source": "google_routes_api",
                    "computed_at": datetime.now(timezone.utc).isoformat(),
                    "expires_at": None,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            enriched_rows.append(_enriched_row(item, route=route, route_source="api"))
        except Exception as exc:
            counters["errors"] += 1
            log_with_fields(
                logger,
                logging.ERROR,
                "Failed to compute route",
                order_id=item["order_id"],
                store_code=item["store_code"],
                destination_address=item["resolved_address"],
                error=str(exc),
            )
            failed_route = RouteResult(
                distance_km=None,
                duration_minutes=None,
                status="API_ERROR",
                raw_response={"error": str(exc)},
            )
            enriched_rows.append(_enriched_row(item, route=failed_route, route_source="api_error"))

    upsert_route_cache(bq_client, settings.route_cache_table, cache_rows_to_insert)
    merge_enriched_orders(bq_client, settings.destination_table, enriched_rows)
    return counters


def _first_value(row: dict[str, Any], aliases: list[str]) -> Any:
    for key in aliases:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _parse_timestamp(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return parser.parse(str(value))


def _build_review_row(
    order_id: str,
    order_code: Any,
    store_code: str,
    order_created_at: datetime | None,
    customer_name: Any,
    comments: Any,
    raw_address: str,
    review_reason: str,
) -> dict[str, Any]:
    return {
        "order_id": order_id,
        "order_code": str(order_code) if order_code is not None else None,
        "store_code": store_code,
        "store": {"latitude": None, "longitude": None},
        "order_created_at": order_created_at,
        "shift": determine_shift(order_created_at),
        "customer_name": str(customer_name) if customer_name is not None else None,
        "source_comments": str(comments) if comments is not None else None,
        "raw_address": raw_address,
        "resolved_address": "VERIFICAR",
        "normalized_address": "VERIFICAR",
        "address_source": "manual_review",
        "requires_review": True,
        "review_reason": review_reason,
        "cache_key": None,
    }


def _enriched_row(item: dict[str, Any], route: RouteResult | None, route_source: str) -> dict[str, Any]:
    return {
        "order_id": item["order_id"],
        "order_code": item["order_code"],
        "store_code": item["store_code"],
        "order_created_at": item["order_created_at"].isoformat() if item["order_created_at"] else None,
        "shift": item["shift"],
        "customer_name": item["customer_name"],
        "source_comments": item["source_comments"],
        "raw_address": item["raw_address"],
        "resolved_address": item["resolved_address"],
        "normalized_address": item["normalized_address"],
        "address_source": item["address_source"],
        "requires_review": item["requires_review"],
        "review_reason": item["review_reason"],
        "distance_km": route.distance_km if route else None,
        "duration_minutes": route.duration_minutes if route else None,
        "route_source": route_source,
        "route_status": route.status if route else "SKIPPED",
        "cache_key": item["cache_key"],
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }


def _dig(item: dict[str, Any], keys: list[str]) -> Any:
    current: Any = item
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
        if current is None:
            return None
    return current
