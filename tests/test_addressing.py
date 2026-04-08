from app.addressing import (
    VERIFICAR_PULSE,
    aplicar_comments_ao_endereco,
    decidir_endereco_inicial,
    extrair_endereco_do_comment,
    normalize_address,
)


def test_normalize_address_removes_accents_and_symbols() -> None:
    assert normalize_address("Rua São João, 123 - Centro") == "RUA SAO JOAO 123 CENTRO"


def test_decidir_endereco_inicial_marca_verificar_pulse_quando_igual_loja() -> None:
    result = decidir_endereco_inicial("10", "Rua da Loja", "Sao Paulo", "01000-000", "Rua da Loja, 10, Sao Paulo, 01000-000")
    assert result.final_address == VERIFICAR_PULSE
    assert result.needs_comments_lookup is True


def test_extrair_endereco_do_comment_remove_cobrar_do_cliente() -> None:
    comment = "Rua Cliente 100\nCOBRAR DO CLIENTE: 12,50"
    assert extrair_endereco_do_comment(comment) == "Rua Cliente 100"


def test_aplicar_comments_ao_endereco_usa_comment_inteiro_limpo() -> None:
    initial = decidir_endereco_inicial("", "", "", "", "Rua Loja, 1")
    final = aplicar_comments_ao_endereco(initial, "Av Brasil 200 COBRAR DO CLIENTE: 5,00")
    assert final.final_address == "Av Brasil 200"
    assert final.address_source == "comments"
