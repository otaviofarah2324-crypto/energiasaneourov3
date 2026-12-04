"""Testes unitários do pareamento bidirecional CEMIG <-> (ACE, ALUPAR, COMERC, NETZ) e auditoria."""

import io
import sys
from pathlib import Path

import openpyxl
from openpyxl.formula.translate import Translator
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rg.extract import (  # noqa: E402
    auditar_registro_extraido,
    calcular_hash_bytes,
    finalizar_extracao_registro,
    normalizar_registro_cemig,
)
from rg.planilha import (  # noqa: E402
    auditar_formulas_planilha,
    gerar_planilha_excel,
    gerar_resumo_conciliacao,
    gravar_registro_com_pareamento,
)


def _criar_modelo_controle_energia() -> bytes:
    """Cria uma planilha Controle_Energia sintética fiel à estrutura oficial (colunas B..AX)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Controle_Energia"

    ws.cell(3, 2).value = "Empresa"
    ws.cell(3, 3).value = "Unidade"
    ws.cell(3, 12).value = "Mês"
    ws.cell(3, 13).value = "Mês 2"
    ws.cell(3, 14).value = "Mês 3"
    ws.cell(3, 15).value = "Ano"
    ws.cell(3, 17).value = "Fonte"
    ws.cell(3, 18).value = "Distribuidora"
    ws.cell(3, 19).value = "Tarifa"
    ws.cell(3, 20).value = "Bandeira"
    ws.cell(3, 28).value = "Consumo Cativo"
    ws.cell(3, 29).value = "Consumo HP"
    ws.cell(3, 30).value = "Consumo HFP"
    ws.cell(3, 31).value = "Consumo Injetado"
    ws.cell(3, 33).value = "Total kWh (AG)"
    ws.cell(3, 34).value = "Tarifa Média (AH)"
    ws.cell(3, 35).value = "Indicador (AI)"
    ws.cell(3, 50).value = "Custo Total (AX)"

    ws.cell(4, 2).value = "Saneouro"
    ws.cell(4, 3).value = "SNO_ZZZ Reservatório Final"
    ws.cell(4, 12).value = "Outubro"
    ws.cell(4, 13).value = "Outubro"
    ws.cell(4, 14).value = "Outubro"
    ws.cell(4, 15).value = 2026
    ws.cell(4, 17).value = "Mercado Cativo (GRID)"
    ws.cell(4, 18).value = "CEMIG"
    ws.cell(4, 19).value = "Baixa Tensão_Convencional"
    ws.cell(4, 20).value = "Vermelha2"
    ws.cell(4, 28).value = 1000.0
    ws.cell(4, 33).value = "=SUM(AB4:AE4)"
    ws.cell(4, 34).value = "=IF(AG4>0,AX4/AG4,0)"
    ws.cell(4, 35).value = "=AX4*1.0"
    ws.cell(4, 50).value = 950.0

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_normalizar_cemig_com_gd_nao_preenche_injetado_e_marca_flag():
    bruto = {
        "concessionaria": "CEMIG",
        "uc": "3010960217",
        "kwh_cativo": 820.0,
        "kwh_injetado": 410.0,
        "valor_total": 430.50,
    }
    tratado = normalizar_registro_cemig(bruto)

    assert tratado["tem_injecao"] is True
    assert tratado["tem_injetada"] is True
    assert tratado["kwh_injetado"] is None
    assert tratado["kwh_cativo"] == 820.0


def test_normalizar_cemig_sem_gd_mantem_flag_falsa():
    bruto = {
        "concessionaria": "CEMIG",
        "uc": "3015305470",
        "kwh_cativo": 300.0,
        "kwh_injetado": 0.0,
        "valor_total": 290.10,
    }
    tratado = normalizar_registro_cemig(bruto)

    assert tratado["tem_injecao"] is False
    assert tratado["kwh_injetado"] is None


def test_auditoria_detecta_anomalia_ocr_e_desvio_historico():
    reg_anomalo = {
        "concessionaria": "CEMIG",
        "uc": "3015305470",
        "kwh_cativo": 200.0,
        "valor_total": 9800.0,
    }
    historico = [{"valor_total": 210.0}, {"valor_total": 225.0}]
    auditado = finalizar_extracao_registro(reg_anomalo, historico_uc=historico)

    assert auditado["precisa_revisao"] is True
    assert len(auditado["alertas"]) == 2
    assert "[ALERTA]" in auditado["observacao"]


def test_hash_bytes_deterministico():
    assert calcular_hash_bytes(b"pdf-1") == calcular_hash_bytes(b"pdf-1")
    assert calcular_hash_bytes(b"pdf-1") != calcular_hash_bytes(b"pdf-2")


def test_controle_energia_cemig_com_gd_cria_guia_auxiliar_abaixo_sem_injetado():
    base_bytes = _criar_modelo_controle_energia()
    reg_cemig = finalizar_extracao_registro(
        {
            "concessionaria": "CEMIG",
            "uc": "664485101894",
            "unidade": "SNO_Sistema Produtor - Miguel Burnier",
            "mes_planilha": "Outubro",
            "ano_planilha": 2026,
            "ordem_mes": "2026-10",
            "tarifa_modalidade": "Baixa Tensão_Convencional",
            "bandeira": "Vermelha2",
            "kwh_cativo": 50.0,
            "kwh_injetado": 907.0,
            "valor_total": 90.55,
            "tem_injecao": True,
        }
    )

    out_bytes = gerar_planilha_excel([reg_cemig], planilha_base_bytes=base_bytes)
    ws = openpyxl.load_workbook(io.BytesIO(out_bytes))["Controle_Energia"]

    assert ws.max_row == 6
    assert ws.cell(4, 3).value == "SNO_Sistema Produtor - Miguel Burnier"
    assert ws.cell(4, 18).value == "CEMIG"
    assert ws.cell(4, 28).value == 50.0
    assert ws.cell(4, 31).value is None
    assert ws.cell(4, 50).value == 90.55

    assert ws.cell(5, 3).value == "SNO_Sistema Produtor - Miguel Burnier"
    assert ws.cell(5, 18).value == "COMERC"
    assert ws.cell(5, 31).value is None
    assert ws.cell(5, 50).value is None

    assert ws.cell(6, 3).value == "SNO_ZZZ Reservatório Final"
    assert ws.cell(6, 33).value == "=SUM(AB6:AE6)"
    assert auditar_formulas_planilha(ws, col_identificador=3) == []


@pytest.mark.parametrize(
    "concessionaria_aux,unidade,esperado_dist_aux,esperado_fonte_cemig",
    [
        ("ACE", "SNO_ETA Funil -  EEAB+Produção", "ACE", "Mercado Livre Incentivado"),
        ("ALUPAR", "SNO_ETA Itacolomi", "ACE", "Mercado Livre Incentivado"),
        ("COMERC", "SNO_Poço Coelhos", "COMERC", "Mercado Cativo (GRID)"),
        ("NETZ", "SNO_Poço Riacho", "NETZ", "Mercado Cativo (GRID)"),
    ],
)
def test_controle_energia_guia_sem_cemig_cria_cemig_em_espera_acima(
    concessionaria_aux, unidade, esperado_dist_aux, esperado_fonte_cemig
):
    base_bytes = _criar_modelo_controle_energia()
    reg_aux = {
        "concessionaria": concessionaria_aux,
        "unidade": unidade,
        "mes_planilha": "Outubro",
        "ano_planilha": 2026,
        "ordem_mes": "2026-10",
        "kwh_injetado": None if concessionaria_aux in {"ACE", "ALUPAR"} else 3980.0,
        "valor_total": 3067.49,
    }

    out_bytes = gerar_planilha_excel([reg_aux], planilha_base_bytes=base_bytes)
    ws = openpyxl.load_workbook(io.BytesIO(out_bytes))["Controle_Energia"]

    assert ws.max_row == 6
    assert ws.cell(4, 3).value == unidade
    assert ws.cell(4, 17).value == esperado_fonte_cemig
    assert ws.cell(4, 18).value == "CEMIG"
    assert ws.cell(4, 28).value is None
    assert ws.cell(4, 29).value is None
    assert ws.cell(4, 30).value is None
    assert ws.cell(4, 31).value is None
    assert ws.cell(4, 50).value is None

    assert ws.cell(5, 3).value == unidade
    assert ws.cell(5, 18).value == esperado_dist_aux
    assert ws.cell(5, 50).value == 3067.49

    assert auditar_formulas_planilha(ws, col_identificador=3) == []
    resumo = gerar_resumo_conciliacao(ws, competencia="Outubro")
    assert f"{unidade} (Outubro/2026)" in resumo["cemig_em_espera"]


def test_controle_energia_conciliacao_sem_duplicidade_em_lotes_separados():
    base_bytes = _criar_modelo_controle_energia()

    reg_netz = {
        "concessionaria": "NETZ",
        "unidade": "SNO_Poço Riacho",
        "mes_planilha": "Outubro",
        "ano_planilha": 2026,
        "ordem_mes": "2026-10",
        "kwh_injetado": 3980.0,
        "valor_total": 3067.49,
    }
    bytes_lote1 = gerar_planilha_excel([reg_netz], planilha_base_bytes=base_bytes)

    reg_cemig = finalizar_extracao_registro(
        {
            "concessionaria": "CEMIG",
            "unidade": "SNO_Poço Riacho",
            "mes_planilha": "Outubro",
            "ano_planilha": 2026,
            "ordem_mes": "2026-10",
            "kwh_cativo": 120.0,
            "kwh_injetado": 3980.0,
            "valor_total": 145.80,
            "tem_injecao": True,
        }
    )
    bytes_lote2 = gerar_planilha_excel([reg_cemig], planilha_base_bytes=bytes_lote1)
    ws = openpyxl.load_workbook(io.BytesIO(bytes_lote2))["Controle_Energia"]

    assert ws.max_row == 6
    assert ws.cell(4, 18).value == "CEMIG"
    assert ws.cell(4, 28).value == 120.0
    assert ws.cell(4, 31).value is None
    assert ws.cell(4, 50).value == 145.80

    assert ws.cell(5, 18).value == "NETZ"
    assert ws.cell(5, 31).value == 3980.0
    assert ws.cell(5, 50).value == 3067.49
    assert auditar_formulas_planilha(ws, col_identificador=3) == []


def test_gravar_registro_com_pareamento_generico():
    cols = {
        "uc": 1,
        "empresa": 2,
        "unidade": 3,
        "fornecedor": 4,
        "competencia": 5,
        "tarifa": 6,
        "consumo_kwh": 7,
        "consumo_injetado": 8,
        "valor_total": 9,
        "status_observacao": 10,
        "saldo_liquido": 33,
    }
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(2, 1).value = "3099999999"
    ws.cell(2, 3).value = "ZZZ FINAL"
    ws.cell(2, 4).value = "CEMIG"
    ws.cell(2, 5).value = "10/2026"
    ws.cell(2, 33).value = "=G2-H2"

    def inserir(w, idx):
        max_r = w.max_row
        w.insert_rows(idx, 1)
        for r in range(max_r + 1, idx, -1):
            v = w.cell(r, 33).value
            if isinstance(v, str) and v.startswith("="):
                w.cell(r, 33).value = Translator(v, origin=f"AG{r - 1}").translate_formula(f"AG{r}")
        w.cell(idx, 33).value = f"=G{idx}-H{idx}"

    def preencher(w, idx, reg, preservar_existentes=False):
        for k, col in cols.items():
            if k == "saldo_liquido":
                continue
            w.cell(idx, col).value = reg.get(k)

    gravar_registro_com_pareamento(
        ws=ws,
        registro={"fornecedor": "NETZ", "uc": "3010960217", "unidade": "ETA", "competencia": "10/2026", "valor_total": 300.0},
        cols=cols,
        fn_inserir_linha_unitaria=inserir,
        fn_preencher_linha=preencher,
        fn_buscar_posicao_alfabetica=lambda w, r: 2,
    )
    assert ws.max_row == 4
    assert ws.cell(2, 4).value == "CEMIG"
    assert ws.cell(3, 4).value == "NETZ"
    assert ws.cell(4, 33).value == "=G4-H4"
