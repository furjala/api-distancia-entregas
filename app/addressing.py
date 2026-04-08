from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


VERIFICAR_PULSE = "VERIFICAR PULSE"
STATUS_VERIFICAR = "VERIFICAR"
DISTANCIA_VERIFICAR = "Verificar"
TEMPO_VERIFICAR = "-"


@dataclass(frozen=True)
class AddressDecision:
    mounted_address: str
    final_address: str
    normalized_final_address: str
    address_source: str
    needs_comments_lookup: bool
    comments_used: bool


def normalize_address(value: str | None) -> str:
    if not value:
        return ""
    normalized = unicodedata.normalize("NFKD", value)
    normalized = normalized.encode("ascii", "ignore").decode("ascii")
    normalized = re.sub(r"[^A-Z0-9]+", " ", normalized.upper())
    return re.sub(r"\s+", " ", normalized).strip()


def montar_endereco(
    street_number: str | None,
    street_name: str | None,
    city_name: str | None,
    postal_code: str | None,
) -> str:
    parts: list[str] = []

    numero = str(street_number or "").strip()
    rua = str(street_name or "").strip()
    cidade = str(city_name or "").strip()
    cep = str(postal_code or "").strip()

    if numero and rua:
        parts.append(f"{rua}, {numero}")
    elif rua:
        parts.append(rua)
    elif numero:
        parts.append(numero)

    if cidade:
        parts.append(cidade)
    if cep:
        parts.append(cep)

    return ", ".join(parts).strip()


def eh_endereco_da_loja(endereco_montado: str, store_address: str | None) -> bool:
    return bool(endereco_montado) and normalize_address(endereco_montado) == normalize_address(store_address)


def extrair_endereco_do_comment(texto: str | None) -> str:
    if not texto:
        return ""

    t = str(texto).replace("\r", " ").replace("\n", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"COBRAR DO CLIENTE[:\s\-]*[\d.,]+", "", t, flags=re.IGNORECASE).strip()
    return t


def decidir_endereco_inicial(
    street_number: str | None,
    street_name: str | None,
    city_name: str | None,
    postal_code: str | None,
    store_address: str | None,
) -> AddressDecision:
    mounted_address = montar_endereco(street_number, street_name, city_name, postal_code)

    if not mounted_address or eh_endereco_da_loja(mounted_address, store_address):
        return AddressDecision(
            mounted_address=mounted_address,
            final_address=VERIFICAR_PULSE,
            normalized_final_address="",
            address_source="order_fields_needs_comments",
            needs_comments_lookup=True,
            comments_used=False,
        )

    return AddressDecision(
        mounted_address=mounted_address,
        final_address=mounted_address,
        normalized_final_address=normalize_address(mounted_address),
        address_source="order_fields",
        needs_comments_lookup=False,
        comments_used=False,
    )


def aplicar_comments_ao_endereco(decision: AddressDecision, comments: str | None) -> AddressDecision:
    if not decision.needs_comments_lookup:
        return decision

    endereco_extraido = extrair_endereco_do_comment(comments)
    if endereco_extraido:
        return AddressDecision(
            mounted_address=decision.mounted_address,
            final_address=endereco_extraido,
            normalized_final_address=normalize_address(endereco_extraido),
            address_source="comments",
            needs_comments_lookup=False,
            comments_used=True,
        )

    return AddressDecision(
        mounted_address=decision.mounted_address,
        final_address=VERIFICAR_PULSE,
        normalized_final_address="",
        address_source="comments_empty",
        needs_comments_lookup=False,
        comments_used=False,
    )
