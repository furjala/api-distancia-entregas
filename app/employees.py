from __future__ import annotations


def build_employee_map(rows: dict[str, dict[str, object]]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for employee_code, row in rows.items():
        first_name = str(row.get("First_Name") or "").strip()
        middle_name = str(row.get("Middle_Name") or "").strip()
        last_name = str(row.get("Last_Name") or "").strip()
        nickname = str(row.get("Nickname") or "").strip()

        nome = " ".join(part for part in [first_name, middle_name, last_name] if part).strip()
        result[str(employee_code)] = {"nome": nome, "nickname": nickname}
    return result


def detect_company(nome: str | None, nickname: str | None) -> str:
    nome_upper = str(nome or "").upper()
    if "RAPIBOY" in nome_upper:
        return "RAPIBOY"
    if "RAPPI" in nome_upper:
        return "RAPPI"
    if "FLASH" in nome_upper:
        return "FLASH"
    if "RAPI" in nome_upper:
        return "RAPI"

    nick_upper = str(nickname or "").upper().strip()
    if not nick_upper:
        return ""
    if "RAPIBOY" in nick_upper:
        return "RAPIBOY"
    if "RAPPI" in nick_upper:
        return "RAPPI"
    if "FLASH" in nick_upper:
        return "FLASH"
    if "RAPI" in nick_upper:
        return "RAPI"
    return nick_upper
