from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from dateutil import parser

from app.addressing import (
    DISTANCIA_VERIFICAR,
    STATUS_VERIFICAR,
    TEMPO_VERIFICAR,
    VERIFICAR_PULSE,
    aplicar_comments_ao_endereco,
    decidir_endereco_inicial,
)
from app.bigquery_client import (
    fetch_comments_for_orders,
    fetch_employees,
    fetch_orders,
    fetch_route_cache,
    fetch_store_locations,
    merge_enriched_orders,
    upsert_route_cache,
)
from app.config import Settings
from app.employees import build_employee_map, detect_company
from app.logging_utils import log_with_fields
from app.metrics import aplicar_metricas_agrupadas, determinar_hora_turno, week_number_monday, weekday_sheets_style
from app.routes_client import RoutesClient


COMMENTS_BATCH_SIZE = 100
MAPS_BATCH_SIZE = 5
MAPS_BATCH_WAIT_SECONDS = 1.5


def run_pipeline(
    settings: Settings,
    bq_client: Any,
    routes_client: RoutesClient,
    logger: logging.Logger,
) -> dict[str, int]:
    stores = fetch_store_locations(bq_client, settings.store_locations_table)
    raw_orders = fetch_orders(
        client=bq_client,
        source_table=settings.source_orders_table,
        start_date=settings.start_date,
        end_date=settings.end_date,
        lookback_hours=settings.lookback_hours,
        max_orders=settings.max_orders_per_run,
        target_location_code=settings.target_location_code,
    )
    employee_map = build_employee_map(fetch_employees(bq_client, settings.source_employees_table))

    log_with_fields(
        logger,
        logging.INFO,
        "Base data loaded",
        orders_count=len(raw_orders),
        stores_count=len(stores),
        employees_count=len(employee_map),
    )

    prepared_rows: list[dict[str, Any]] = []
    pending_comments: dict[str, list[str]] = {}

    for order in raw_orders:
        location_code = str(order.get("Location_Code") or "").strip()
        order_number = str(order.get("Order_Number") or "").strip()
        store = stores.get(location_code, {})
        address_decision = decidir_endereco_inicial(
            street_number=_as_str(order.get("OrderStreetNumber")),
            street_name=_as_str(order.get("OrderStreetName")),
            city_name=_as_str(order.get("OrderCityName")),
            postal_code=_as_str(order.get("OrderPostalCode")),
            store_address=_as_str(store.get("formatted_address")),
        )

        row = {
            "location_code": location_code,
            "localstore": location_code,
            "order_date_dt": _parse_timestamp(order.get("Order_Date")),
            "order_phone_number": _as_str(order.get("OrderPhoneNumber")),
            "order_number": order_number,
            "driver_id": _as_str(order.get("Driver_ID")),
            "customer_name": _as_str(order.get("Customer_Name")),
            "order_run_stop_count": order.get("OrderRunStopCount"),
            "actual_order_date_dt": _parse_timestamp(order.get("Actual_Order_Date")),
            "order_street_number": _as_str(order.get("OrderStreetNumber")),
            "order_street_name": _as_str(order.get("OrderStreetName")),
            "order_city_name": _as_str(order.get("OrderCityName")),
            "order_postal_code": _as_str(order.get("OrderPostalCode")),
            "mounted_address": address_decision.mounted_address,
            "final_address": address_decision.final_address,
            "normalized_final_address": address_decision.normalized_final_address,
            "address_source": address_decision.address_source,
            "comments": "",
            "comments_lookup_performed": address_decision.needs_comments_lookup,
            "comments_lookup_hit": False,
            "outbound_drive_time_minutes": _secs_to_minutes(order.get("OutboundDriveTimeSecs")),
            "store": store,
            "store_ready": bool(store and store.get("latitude") is not None and store.get("longitude") is not None),
        }

        if address_decision.needs_comments_lookup and location_code and order_number.isdigit():
            pending_comments.setdefault(location_code, []).append(order_number)

        prepared_rows.append(row)

    comments_map = _load_comments_map(bq_client, settings, pending_comments)

    for row in prepared_rows:
        if not row["comments_lookup_performed"]:
            continue
        comments = comments_map.get((row["location_code"], row["order_number"]), "")
        final_decision = aplicar_comments_ao_endereco(
            decidir_endereco_inicial(
                street_number=row["order_street_number"],
                street_name=row["order_street_name"],
                city_name=row["order_city_name"],
                postal_code=row["order_postal_code"],
                store_address=_as_str(row["store"].get("formatted_address")),
            ),
            comments,
        )
        row["comments"] = comments
        row["comments_lookup_hit"] = bool(comments)
        row["final_address"] = final_decision.final_address
        row["normalized_final_address"] = final_decision.normalized_final_address
        row["address_source"] = final_decision.address_source

    cache_candidates = [
        _cache_key(row["location_code"], row["normalized_final_address"])
        for row in prepared_rows
        if _is_valid_destination(row["final_address"]) and row["normalized_final_address"]
    ]
    cached_routes = fetch_route_cache(bq_client, settings.route_cache_table, cache_candidates)

    new_cache_rows: list[dict[str, Any]] = []
    pending_api_after_sleep = 0
    counters = {
        "orders_seen": len(prepared_rows),
        "comments_queries": len(pending_comments),
        "cache_hits": 0,
        "api_calls": 0,
        "review_only": 0,
        "errors": 0,
    }

    for row in prepared_rows:
        employee = employee_map.get(row["driver_id"], {"nome": "", "nickname": ""})
        row["specialist_name"] = employee.get("nome", "")
        row["specialist_nickname"] = employee.get("nickname", "")
        row["company_name"] = detect_company(row["specialist_name"], row["specialist_nickname"])

        hora, turno = determinar_hora_turno(row["actual_order_date_dt"])
        row["hora"] = hora
        row["turno"] = turno
        row["semana"] = week_number_monday(row["order_date_dt"]) if row["order_date_dt"] else None
        row["dia_semana"] = weekday_sheets_style(row["order_date_dt"]) if row["order_date_dt"] else None

        route = None
        route_source = ""
        route_status = STATUS_VERIFICAR
        distance_label: str | None = DISTANCIA_VERIFICAR
        google_maps_time_minutes: int | None = None
        distance_km: float | None = None

        if not row["store_ready"]:
            counters["review_only"] += 1
            route_source = "skipped_missing_store"
            row["distance_label"] = DISTANCIA_VERIFICAR
            row["route_status"] = STATUS_VERIFICAR
            row["google_maps_time_minutes"] = None
            row["distance_km"] = None
        elif not _is_valid_destination(row["final_address"]):
            counters["review_only"] += 1
            route_source = "skipped_invalid_address"
            google_maps_time_minutes = None
        else:
            cache_key = _cache_key(row["location_code"], row["normalized_final_address"])
            row["cache_key"] = cache_key
            cached = cached_routes.get(cache_key)
            if cached:
                counters["cache_hits"] += 1
                distance_km = _as_float(cached.get("distance_km"))
                google_maps_time_minutes = _as_int(cached.get("duration_minutes"))
                route_status = _classify_distance(distance_km) if distance_km is not None else STATUS_VERIFICAR
                distance_label = None if distance_km is not None else DISTANCIA_VERIFICAR
                route_source = "cache"
            else:
                try:
                    counters["api_calls"] += 1
                    pending_api_after_sleep += 1
                    route = routes_client.compute_route(
                        origin_lat=float(row["store"]["latitude"]),
                        origin_lng=float(row["store"]["longitude"]),
                        destination_address=row["final_address"],
                    )
                    if route.distance_km is not None and route.duration_minutes is not None:
                        distance_km = round(route.distance_km, 2)
                        google_maps_time_minutes = int(round(route.duration_minutes))
                        route_status = _classify_distance(distance_km)
                        distance_label = None
                        route_source = "api"
                        new_cache_rows.append(
                            {
                                "cache_key": cache_key,
                                "store_code": row["location_code"],
                                "destination_address": row["final_address"],
                                "normalized_destination_address": row["normalized_final_address"],
                                "distance_km": distance_km,
                                "duration_minutes": google_maps_time_minutes,
                                "api_status": route.status,
                                "source": "google_routes_api",
                                "computed_at": datetime.now(timezone.utc).isoformat(),
                                "created_at": datetime.now(timezone.utc).isoformat(),
                                "updated_at": datetime.now(timezone.utc).isoformat(),
                            }
                        )
                    else:
                        route_status = STATUS_VERIFICAR
                        distance_label = DISTANCIA_VERIFICAR
                        route_source = "api_empty"
                except Exception as exc:
                    counters["errors"] += 1
                    route_status = STATUS_VERIFICAR
                    distance_label = DISTANCIA_VERIFICAR
                    route_source = "api_error"
                    log_with_fields(
                        logger,
                        logging.ERROR,
                        "Failed to compute route",
                        order_number=row["order_number"],
                        location_code=row["location_code"],
                        final_address=row["final_address"],
                        error=str(exc),
                    )
                if pending_api_after_sleep >= MAPS_BATCH_SIZE:
                    time.sleep(MAPS_BATCH_WAIT_SECONDS)
                    pending_api_after_sleep = 0

        row["distance_km"] = distance_km
        row["distance_label"] = distance_label
        row["route_status"] = route_status
        row["route_source"] = route_source
        row["google_maps_time_minutes"] = google_maps_time_minutes

        row["run_time_somente_ida_minutes"] = (
            round(row["outbound_drive_time_minutes"] / 2.0, 2)
            if row["outbound_drive_time_minutes"] is not None
            else None
        )
        if (
            row["run_time_somente_ida_minutes"] is not None
            and row["run_time_somente_ida_minutes"] > 0
            and google_maps_time_minutes is not None
        ):
            row["metric_y"] = 1 - (google_maps_time_minutes / row["run_time_somente_ida_minutes"])
        else:
            row["metric_y"] = None

        row["faixa_ate_5km"] = 1 if distance_km is not None and distance_km <= 5 else 0
        row["faixa_5_a_7km"] = 1 if distance_km is not None and 5 < distance_km <= 7 else 0
        row["faixa_7_a_10km"] = 1 if distance_km is not None and 7 < distance_km <= 10 else 0

    prepared_rows = aplicar_metricas_agrupadas(prepared_rows)

    output_rows = [_serialize_row(row) for row in prepared_rows]
    upsert_route_cache(bq_client, settings.route_cache_table, new_cache_rows)
    merge_enriched_orders(bq_client, settings.destination_table, output_rows)
    return counters


def _load_comments_map(bq_client: Any, settings: Settings, pending_comments: dict[str, list[str]]) -> dict[tuple[str, str], str]:
    comments_map: dict[tuple[str, str], str] = {}
    for location_code, order_numbers in pending_comments.items():
        unique_numbers = sorted(set(order_numbers))
        for offset in range(0, len(unique_numbers), COMMENTS_BATCH_SIZE):
            batch = unique_numbers[offset : offset + COMMENTS_BATCH_SIZE]
            result = fetch_comments_for_orders(
                client=bq_client,
                source_table=settings.source_orders_table,
                location_code=location_code,
                order_numbers=batch,
                comments_lookback_days=settings.comments_lookback_days,
            )
            for order_number, comments in result.items():
                comments_map[(location_code, order_number)] = comments
    return comments_map


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "location_code": row["location_code"],
        "localstore": row["localstore"],
        "order_date": row["order_date_dt"].isoformat() if row["order_date_dt"] else None,
        "order_phone_number": row["order_phone_number"],
        "order_number": row["order_number"],
        "driver_id": row["driver_id"],
        "customer_name": row["customer_name"],
        "order_run_stop_count": row["order_run_stop_count"],
        "actual_order_date": row["actual_order_date_dt"].isoformat() if row["actual_order_date_dt"] else None,
        "order_street_number": row["order_street_number"],
        "order_street_name": row["order_street_name"],
        "order_city_name": row["order_city_name"],
        "order_postal_code": row["order_postal_code"],
        "mounted_address": row["mounted_address"],
        "final_address": row["final_address"],
        "normalized_final_address": row["normalized_final_address"],
        "address_source": row["address_source"],
        "comments": row["comments"],
        "comments_lookup_performed": row["comments_lookup_performed"],
        "comments_lookup_hit": row["comments_lookup_hit"],
        "outbound_drive_time_minutes": row["outbound_drive_time_minutes"],
        "run_time_somente_ida_minutes": row["run_time_somente_ida_minutes"],
        "google_maps_time_minutes": row["google_maps_time_minutes"] if row["google_maps_time_minutes"] is not None else TEMPO_VERIFICAR,
        "distance_km": row["distance_km"],
        "distance_label": row["distance_label"],
        "route_status": row["route_status"],
        "route_source": row["route_source"],
        "cache_key": row.get("cache_key"),
        "specialist_name": row["specialist_name"],
        "specialist_nickname": row["specialist_nickname"],
        "company_name": row["company_name"],
        "hora": row["hora"],
        "turno": row["turno"],
        "semana": row["semana"],
        "dia_semana": row["dia_semana"],
        "metric_y": row["metric_y"],
        "faixa_ate_5km": row["faixa_ate_5km"],
        "faixa_5_a_7km": row["faixa_5_a_7km"],
        "faixa_7_a_10km": row["faixa_7_a_10km"],
        "grupo_total_ate_5km": row["grupo_total_ate_5km"],
        "grupo_ate_10": row["grupo_ate_10"],
        "grupo_maior_10": row["grupo_maior_10"],
        "grupo_total_5_a_7km": row["grupo_total_5_a_7km"],
        "grupo_total_7_a_10km": row["grupo_total_7_a_10km"],
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }


def _is_valid_destination(final_address: str) -> bool:
    return bool(final_address) and final_address not in {VERIFICAR_PULSE, "VERIFICAR ENDEREÇO", "VERIFICAR ENDERECO"}


def _classify_distance(distance_km: float) -> str:
    return "FA" if distance_km > 5 else "DENTRO"


def _cache_key(location_code: str, normalized_address: str) -> str:
    return f"{location_code}::{normalized_address}"


def _parse_timestamp(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return parser.parse(str(value))


def _secs_to_minutes(value: Any) -> float | None:
    try:
        secs = float(value or 0)
    except (TypeError, ValueError):
        return None
    return round(secs / 60.0, 2) if secs else None


def _as_str(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _as_float(value: Any) -> float | None:
    try:
        return None if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    try:
        return None if value in (None, "") else int(round(float(value)))
    except (TypeError, ValueError):
        return None
