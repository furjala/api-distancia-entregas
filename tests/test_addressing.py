from datetime import datetime, timezone

from app.addressing import determine_shift, extract_address_from_comments, normalize_address, resolve_delivery_address


def test_normalize_address_removes_accents_and_symbols() -> None:
    assert normalize_address("Rua São João, 123 - Centro") == "RUA SAO JOAO 123 CENTRO"


def test_extract_address_from_comments() -> None:
    comments = "Cliente informou endereco: Avenida Paulista, 1000, Bela Vista, Sao Paulo"
    assert extract_address_from_comments(comments) == "Avenida Paulista, 1000, Bela Vista, Sao Paulo"


def test_resolve_delivery_address_uses_comments_when_same_as_store() -> None:
    result = resolve_delivery_address(
        order_address="Rua da Loja, 10, Centro",
        store_address="Rua da Loja, 10, Centro",
        comments="Entregar em: Rua do Cliente 200, Bairro Novo",
    )
    assert result.requires_review is False
    assert result.source == "comments"
    assert result.resolved_address == "Rua do Cliente 200, Bairro Novo"


def test_resolve_delivery_address_marks_review_when_same_as_store_without_alternative() -> None:
    result = resolve_delivery_address(
        order_address="Rua da Loja, 10, Centro",
        store_address="Rua da Loja, 10, Centro",
        comments="Cliente retirara no balcao",
    )
    assert result.requires_review is True
    assert result.resolved_address == "VERIFICAR"


def test_determine_shift_boundaries() -> None:
    assert determine_shift(datetime(2024, 1, 1, 11, 0, tzinfo=timezone.utc)) == "almoco"
    assert determine_shift(datetime(2024, 1, 1, 17, 0, tzinfo=timezone.utc)) == "noite"
    assert determine_shift(datetime(2024, 1, 1, 5, 0, tzinfo=timezone.utc)) == "madrugada"
    assert determine_shift(datetime(2024, 1, 1, 6, 0, tzinfo=timezone.utc)) == "fora_turno"
