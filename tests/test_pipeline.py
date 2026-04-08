from datetime import datetime

from app.employees import build_employee_map, detect_company
from app.metrics import aplicar_metricas_agrupadas, determinar_hora_turno, week_number_monday, weekday_sheets_style
from app.pipeline import _serialize_row


def test_detect_company_prefers_name_then_nickname() -> None:
    assert detect_company("Joao Rappi Entregas", "Outro") == "RAPPI"
    assert detect_company("", "flash moto") == "FLASH"
    assert detect_company("", "parceiro xyz") == "PARCEIRO XYZ"


def test_build_employee_map_concatenates_names() -> None:
    rows = {
        "1": {
            "First_Name": "Maria",
            "Middle_Name": "de",
            "Last_Name": "Souza",
            "Nickname": "Rappi Gold",
        }
    }
    result = build_employee_map(rows)
    assert result["1"]["nome"] == "Maria de Souza"
    assert result["1"]["nickname"] == "Rappi Gold"


def test_determinar_hora_turno_matches_sheet_logic() -> None:
    assert determinar_hora_turno(datetime(2024, 1, 1, 10, 0)) == (10, "MANHÃ")
    assert determinar_hora_turno(datetime(2024, 1, 1, 17, 0)) == (17, "NOITE")
    assert determinar_hora_turno(datetime(2024, 1, 1, 5, 0)) == (5, "CORUJÃO")
    assert determinar_hora_turno(datetime(2024, 1, 1, 6, 0)) == (6, "VERIFICAR")


def test_weekday_and_week_number_follow_sheet_rules() -> None:
    data = datetime(2024, 1, 7)
    assert weekday_sheets_style(data) == 1
    assert week_number_monday(datetime(2024, 1, 1)) == 1


def test_aplicar_metricas_agrupadas_sums_by_date_driver_turno() -> None:
    rows = [
        {
            "order_date_dt": datetime(2024, 1, 1, 12, 0),
            "driver_id": "D1",
            "turno": "MANHÃ",
            "faixa_ate_5km": 1,
            "faixa_5_a_7km": 0,
            "faixa_7_a_10km": 0,
        },
        {
            "order_date_dt": datetime(2024, 1, 1, 13, 0),
            "driver_id": "D1",
            "turno": "MANHÃ",
            "faixa_ate_5km": 1,
            "faixa_5_a_7km": 1,
            "faixa_7_a_10km": 0,
        },
    ]
    result = aplicar_metricas_agrupadas(rows)
    assert result[0]["grupo_total_ate_5km"] == 2
    assert result[0]["grupo_ate_10"] == 2
    assert result[0]["grupo_total_5_a_7km"] == 1


def test_serialize_row_calculates_metric_y_and_localstore_equals_location_code() -> None:
    row = {
        "location_code": "L001",
        "localstore": "L001",
        "order_date_dt": datetime(2024, 1, 1, 12, 0),
        "order_phone_number": "11999999999",
        "order_number": "123",
        "driver_id": "D1",
        "customer_name": "Maria",
        "order_run_stop_count": 2,
        "actual_order_date_dt": datetime(2024, 1, 1, 13, 0),
        "order_street_number": "10",
        "order_street_name": "Rua A",
        "order_city_name": "Sao Paulo",
        "order_postal_code": "01000-000",
        "mounted_address": "Rua A, 10, Sao Paulo, 01000-000",
        "final_address": "Rua A, 10, Sao Paulo, 01000-000",
        "normalized_final_address": "RUA A 10 SAO PAULO 01000 000",
        "address_source": "order_fields",
        "comments": "",
        "comments_lookup_performed": False,
        "comments_lookup_hit": False,
        "outbound_drive_time_minutes": 20.0,
        "run_time_somente_ida_minutes": 10.0,
        "google_maps_time_minutes": 15,
        "distance_km": 4.2,
        "distance_label": None,
        "route_status": "DENTRO",
        "route_source": "cache",
        "cache_key": "L001::RUA A 10 SAO PAULO 01000 000",
        "specialist_name": "Maria Silva",
        "specialist_nickname": "Rappi",
        "company_name": "RAPPI",
        "hora": 13,
        "turno": "MANHÃ",
        "semana": 1,
        "dia_semana": 2,
        "metric_y": -0.5,
        "faixa_ate_5km": 1,
        "faixa_5_a_7km": 0,
        "faixa_7_a_10km": 0,
        "grupo_total_ate_5km": 1,
        "grupo_ate_10": 1,
        "grupo_maior_10": 0,
        "grupo_total_5_a_7km": 0,
        "grupo_total_7_a_10km": 0,
    }
    result = _serialize_row(row)
    assert result["localstore"] == "L001"
    assert result["run_time_somente_ida_minutes"] == 10.0
    assert result["metric_y"] == -0.5


def test_serialize_row_keeps_metric_y_null_when_w_is_zero() -> None:
    row = {
        "location_code": "L001",
        "localstore": "L001",
        "order_date_dt": datetime(2024, 1, 1, 12, 0),
        "order_phone_number": "11999999999",
        "order_number": "123",
        "driver_id": "D1",
        "customer_name": "Maria",
        "order_run_stop_count": 2,
        "actual_order_date_dt": datetime(2024, 1, 1, 13, 0),
        "order_street_number": "10",
        "order_street_name": "Rua A",
        "order_city_name": "Sao Paulo",
        "order_postal_code": "01000-000",
        "mounted_address": "Rua A, 10, Sao Paulo, 01000-000",
        "final_address": "Rua A, 10, Sao Paulo, 01000-000",
        "normalized_final_address": "RUA A 10 SAO PAULO 01000 000",
        "address_source": "order_fields",
        "comments": "",
        "comments_lookup_performed": False,
        "comments_lookup_hit": False,
        "outbound_drive_time_minutes": 0.0,
        "run_time_somente_ida_minutes": 0.0,
        "google_maps_time_minutes": 15,
        "distance_km": 4.2,
        "distance_label": None,
        "route_status": "DENTRO",
        "route_source": "cache",
        "cache_key": "L001::RUA A 10 SAO PAULO 01000 000",
        "specialist_name": "Maria Silva",
        "specialist_nickname": "Rappi",
        "company_name": "RAPPI",
        "hora": 13,
        "turno": "MANHÃ",
        "semana": 1,
        "dia_semana": 2,
        "metric_y": None,
        "faixa_ate_5km": 1,
        "faixa_5_a_7km": 0,
        "faixa_7_a_10km": 0,
        "grupo_total_ate_5km": 1,
        "grupo_ate_10": 1,
        "grupo_maior_10": 0,
        "grupo_total_5_a_7km": 0,
        "grupo_total_7_a_10km": 0,
    }
    result = _serialize_row(row)
    assert result["metric_y"] is None
