from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ResolvedAddress:
    raw_address: str
    resolved_address: str
    normalized_address: str
    source: str
    requires_review: bool
    review_reason: str | None


ADDRESS_COMMENT_PATTERNS = [
    re.compile(r"(?:end(?:erec|er)e?o?|address|entregar em)\s*[:\-]\s*(.+)", re.IGNORECASE),
    re.compile(r"(?:rua|av(?:enida)?|travessa|alameda|rodovia)\s+[^|;\n]+", re.IGNORECASE),
]


def normalize_address(value: str | None) -> str:
    if not value:
        return ""
    normalized = unicodedata.normalize("NFKD", value)
    normalized = normalized.encode("ascii", "ignore").decode("ascii")
    normalized = re.sub(r"[^A-Z0-9]+", " ", normalized.upper())
    return re.sub(r"\s+", " ", normalized).strip()


def compose_address(parts: list[str | None]) -> str:
    filtered = [part.strip() for part in parts if part and part.strip()]
    return ", ".join(filtered)


def extract_address_from_comments(comments: str | None) -> str | None:
    if not comments:
        return None
    compact = " ".join(comments.split())
    for pattern in ADDRESS_COMMENT_PATTERNS:
        match = pattern.search(compact)
        if match:
            candidate = match.group(1).strip() if match.groups() else match.group(0).strip()
            if len(candidate) >= 10:
                return candidate
    return None


def resolve_delivery_address(
    order_address: str,
    store_address: str,
    comments: str | None,
) -> ResolvedAddress:
    normalized_order = normalize_address(order_address)
    normalized_store = normalize_address(store_address)

    if not normalized_order:
        return ResolvedAddress(
            raw_address=order_address,
            resolved_address="VERIFICAR",
            normalized_address="VERIFICAR",
            source="missing",
            requires_review=True,
            review_reason="Endereco ausente no pedido",
        )

    if normalized_order != normalized_store:
        return ResolvedAddress(
            raw_address=order_address,
            resolved_address=order_address,
            normalized_address=normalized_order,
            source="order_fields",
            requires_review=False,
            review_reason=None,
        )

    extracted = extract_address_from_comments(comments)
    if extracted:
        normalized_extracted = normalize_address(extracted)
        if normalized_extracted and normalized_extracted != normalized_store:
            return ResolvedAddress(
                raw_address=order_address,
                resolved_address=extracted,
                normalized_address=normalized_extracted,
                source="comments",
                requires_review=False,
                review_reason=None,
            )

    return ResolvedAddress(
        raw_address=order_address,
        resolved_address="VERIFICAR",
        normalized_address="VERIFICAR",
        source="manual_review",
        requires_review=True,
        review_reason="Endereco do pedido igual ao da loja e sem alternativa valida em comments",
    )


def determine_shift(order_dt: datetime | None) -> str:
    if order_dt is None:
        return "desconhecido"
    hour = order_dt.hour
    minute = order_dt.minute
    if (hour, minute) >= (11, 0) and (hour, minute) <= (16, 59):
        return "almoco"
    if (hour, minute) >= (17, 0) and (hour, minute) <= (23, 59):
        return "noite"
    if (hour, minute) >= (0, 0) and (hour, minute) <= (5, 0):
        return "madrugada"
    return "fora_turno"
