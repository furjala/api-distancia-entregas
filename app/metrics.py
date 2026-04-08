from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any


def parse_numero_planilha(valor: Any) -> float | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)

    txt = str(valor).strip()
    if not txt:
        return None
    txt = txt.replace(".", "").replace(",", ".")
    try:
        return float(txt)
    except ValueError:
        return None


def determinar_hora_turno(actual_order_date: datetime | None) -> tuple[int | None, str]:
    if actual_order_date is None:
        return None, ""

    hora = actual_order_date.hour
    if 10 <= hora <= 16:
        return hora, "MANHÃ"
    if 17 <= hora <= 23:
        return hora, "NOITE"
    if 0 <= hora <= 5:
        return hora, "CORUJÃO"
    return hora, "VERIFICAR"


def weekday_sheets_style(data: datetime) -> int:
    iso = data.isoweekday()
    return 1 if iso == 7 else iso + 1


def week_number_monday(data: datetime) -> int:
    d = datetime(data.year, data.month, data.day)
    start = datetime(d.year, 1, 1)
    start_day = start.weekday()
    diff_days = (d - start).days
    return ((diff_days + start_day) // 7) + 1


def montar_chave_grupo(order_date: datetime | None, driver_id: str, turno: str) -> str:
    if not order_date or not driver_id or not turno:
        return ""
    return f"{order_date.date().isoformat()}||{driver_id}||{turno}"


def aplicar_metricas_agrupadas(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    soma_z: dict[str, int] = defaultdict(int)
    soma_aa: dict[str, int] = defaultdict(int)
    soma_ab: dict[str, int] = defaultdict(int)

    for row in rows:
        chave = montar_chave_grupo(row.get("order_date_dt"), str(row.get("driver_id") or "").strip(), str(row.get("turno") or "").strip())
        row["group_key"] = chave
        if not chave:
            continue
        soma_z[chave] += int(row.get("faixa_ate_5km") or 0)
        soma_aa[chave] += int(row.get("faixa_5_a_7km") or 0)
        soma_ab[chave] += int(row.get("faixa_7_a_10km") or 0)

    for row in rows:
        chave = row.get("group_key") or ""
        if not chave:
            row["grupo_total_ate_5km"] = 0
            row["grupo_ate_10"] = 0
            row["grupo_maior_10"] = 0
            row["grupo_total_5_a_7km"] = 0
            row["grupo_total_7_a_10km"] = 0
            continue

        ac = soma_z[chave]
        af = soma_aa[chave]
        ag = soma_ab[chave]
        row["grupo_total_ate_5km"] = ac
        row["grupo_ate_10"] = ac if ac <= 10 else 0
        row["grupo_maior_10"] = ac if ac > 10 else 0
        row["grupo_total_5_a_7km"] = af
        row["grupo_total_7_a_10km"] = ag

    return rows
