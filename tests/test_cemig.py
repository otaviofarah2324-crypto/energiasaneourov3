"""Fatura CEMIG Grupo A (TUSD Livre A4 Verde): kWh HP/HFP vêm de 'Componente Encargo HP/HFP'."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rg.extract import parse_fatura_cemig  # noqa: E402

TEXTO_PROJ_SORRIA = """OURO PRETO SERV SANEAMENTO S A SANEOURO
N.º DA UNIDADE CONSUMIDORA 7.214.976.018-75
Referente a Vencimento Valor a pagar (R$)
OUT/2026 13/11/2026 32.827,09
Classe Subclasse Modalidade Tarifária
Comercial Outros serviços TUSD Livre A4 Verde
Itens da Fatura Unid. Quant. Prego Unit. (Rs) Valor (R$) PIS/COFINS Base Calc. Aliq. ICMS Tarifa Unit.
Componente Fio HFP kW 122 30,60367914 3.733,63 161,64 3.733,63 18,00 672,05 23,77000000
Componente Encargo HFP kWh 78.231 0,23920309 18.713,08 810,20 18.713,08 18,00 3.368,35 0,18579000
Componente Encargo HP kWh 7.085 2,46292024 17.449,78 755,50 17.449,78 18,00 3.140,96 1,91296000
Enc Cta Esc Hidr REN 1008/2022 kWh 85.316 0,00547184 466,81 20,20 466,81 18,00 84,02 0,00425000
Contrib Ilum Publica Municipal 32,29
TOTAL 32.827,09 1.747,54  40.363,30 7.265,38
"""


def test_hp_hfp_com_ponto_de_milhar():
    reg = parse_fatura_cemig(TEXTO_PROJ_SORRIA, "Projeto_Sorria_721497601875.pdf")
    assert reg["kwh_hp"] == 7085.0
    assert reg["kwh_hfp"] == 78231.0
    assert reg["kwh_medido"] == 85316.0
    assert reg["valor_total"] == 32827.09
    assert not reg["observacao"]


def test_kw_de_demanda_nao_vira_kwh():
    # "Componente Fio HFP s/ ICMS ... kW 11" e "Componente Fio HFP ... kW 49" são demanda (kW), não energia
    texto = TEXTO_PROJ_SORRIA.replace(
        "Componente Fio HFP kW 122",
        "Componente Fio HFP s/ ICMS kW 11 25,09 276,04\nComponente Fio HFP kW 122",
    )
    reg = parse_fatura_cemig(texto, "x.pdf")
    assert (reg["kwh_hp"], reg["kwh_hfp"]) == (7085.0, 78231.0)
