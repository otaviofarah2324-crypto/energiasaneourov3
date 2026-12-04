"""Teste rápido do parser CEMIG B3 (Custo de Disponibilidade e GD I)."""

from rg.extract import parse_fatura_cemig


def test_custo_disponibilidade():
    texto = """CEMIG
    RUA PROF ANTONIO DE PAULA RIBAS 271 CX
    AGUA LIMPA
    35404-352 OURO PRETO, MG
    N.º DA UNIDADE CONSUMIDORA
    12.665.315.018-10
    Referente a NOV/2026
    Vencimento 05/12/2026
    Valor a pagar (R$) 47,66
    Custo de Disponibilidade | | | 0,95364231 | 47,66 | 2,50
    Energia kWh | APK241125111 | 4 | 4 | 1 | 0
    """
    res = parse_fatura_cemig(texto, "Caixa 4_agua limpa_1266531501810.pdf")
    assert res["uc"] == "1266531501810"
    assert res["valor_cativo"] == 47.66
    assert res["valor_total"] == 47.66
    assert res["referencia"] == "NOV/2026"


def test_gd_miguel_burnier():
    texto = """CEMIG
    RUA MANOEL GONCALVES 4000 BG
    MIGUEL BURNIER
    35414-000 OURO PRETO, MG
    N.º DA UNIDADE CONSUMIDORA
    6.644.851.018-94
    Referente a NOV/2026
    Vencimento 27/12/2026
    Valor a pagar (R$) 90,55
    Energia Elétrica | kWh | 50 | 1,16297843 | 58,12 | 2,50
    Energia SCEE s/ ICMS | kWh | 907 | 0,65827703 | 597.05 | 31.52
    Energia compensada GD I | kWh | 907 | 0,62352000 | -565,53 | 0,00
    Contrib Ilum Publica Municipal | | | | 32,29
    Compensação DIC mensal - 07/2026 | | | | -31,38
    Energia kWh | APK266400419 | 0 | 316 | 1 | 316
    Energia kWh | ΑΕΑ050032360 | 11.819 | 12.460 | 1 | 641
    """
    res = parse_fatura_cemig(texto, "Sistema produtor Miguel Burnier_664485101894.pdf")
    assert res["uc"] == "664485101894"
    assert res["kwh_cativo"] == 50.0
    assert res["valor_cativo"] == 58.12
    assert res["kwh_injetado"] == 907.0
    assert res["valor_injetado"] == 31.52
    assert res["outros_valores"] == 0.91
    assert res["valor_total"] == 90.55
    assert res["kwh_medido"] == 957.0


if __name__ == "__main__":
    test_custo_disponibilidade()
    test_gd_miguel_burnier()
    print("OK - Todos os testes passaram.")
