from datetime import datetime, timezone

from app.pipeline import _enriched_row
from app.routes_client import RouteResult


def test_enriched_row_builds_expected_payload() -> None:
    item = {
        "order_id": "1",
        "order_code": "ABC",
        "store_code": "LOJA_1",
        "order_created_at": datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc),
        "shift": "almoco",
        "customer_name": "Maria",
        "source_comments": "ok",
        "raw_address": "Rua A, 1",
        "resolved_address": "Rua A, 1",
        "normalized_address": "RUA A 1",
        "address_source": "order_fields",
        "requires_review": False,
        "review_reason": None,
        "cache_key": "LOJA_1::RUA A 1",
    }
    route = RouteResult(distance_km=3.2, duration_minutes=11.5, status="OK", raw_response={})

    result = _enriched_row(item, route=route, route_source="api")

    assert result["order_id"] == "1"
    assert result["distance_km"] == 3.2
    assert result["duration_minutes"] == 11.5
    assert result["route_status"] == "OK"
    assert result["route_source"] == "api"
