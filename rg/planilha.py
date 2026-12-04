"""Atualização da planilha Controle_Energia (rg energia.xlsx) preservando fórmulas, estilos e padrão SNO_."""

import io
from copy import copy
from typing import Any, Dict, List, Optional, Tuple

import openpyxl

from .config import UNIDADES_ALTA_TENSAO


def _copiar_estilo_linha(ws, src_row: int, dst_row: int, max_col: int = 64) -> None:
    """Clona estilos e fórmulas ajustando o número da linha nas referências relativas."""
    ws.row_dimensions[dst_row].height = ws.row_dimensions[src_row].height
    for col in range(1, max_col + 1):
        src = ws.cell(src_row, col)
        dst = ws.cell(dst_row, col)
        val = src.value
        if isinstance(val, str) and val.startswith("="):
            val = val.replace(f"$C{src_row}", f"$C{dst_row}")
            for pref in ("AH", "AI", "AC", "AD", "AE", "AB", "AG", "AZ", "AX", "Q", "D"):
                val = val.replace(f"{pref}{src_row}", f"{pref}{dst_row}")
        dst.value = val
        if src.has_style:
            dst.font = copy(src.font)
            dst.fill = copy(src.fill)
            dst.border = copy(src.border)
            dst.alignment = copy(src.alignment)
            dst.number_format = src.number_format


def _chave_linha(ws, row: int) -> Tuple[str, str, str]:
    """Chave (Mês, Unidade SNO_, Distribuidora/Fonte) para localizar linhas existentes."""
    mes = str(ws.cell(row, 12).value or "").strip().lower()
    unidade = str(ws.cell(row, 3).value or "").strip()
    dist = str(ws.cell(row, 18).value or "").strip().upper()
    return mes, unidade, dist


def _aplicar_registro_na_linha(ws, row: int, reg: Dict[str, Any]) -> None:
    """Grava os campos medidos e financeiros na linha do padrão Controle_Energia."""
    conc = (reg.get("concessionaria") or "").upper()
    unidade = reg.get("unidade") or ""

    ws.cell(row, 2).value = "Saneouro"
    if unidade:
        ws.cell(row, 3).value = unidade
    if reg.get("mes_planilha"):
        for col_m in (12, 13, 14):
            ws.cell(row, col_m).value = reg["mes_planilha"]
    if reg.get("ano_planilha"):
        ws.cell(row, 15).value = reg["ano_planilha"]

    if conc in ("ACE", "ALUPAR", "ALUPAR / ACE"):
        tarifa = UNIDADES_ALTA_TENSAO.get(unidade, {}).get("ace_tarifa", "Alta Tensão_Verde")
        ws.cell(row, 17).value = "Mercado Livre Incentivado"
        ws.cell(row, 18).value = "ACE"
        ws.cell(row, 19).value = tarifa
        ws.cell(row, 20).value = "Vermelha2"
        ws.cell(row, 28).value = None
        ws.cell(row, 29).value = None
        ws.cell(row, 30).value = None
        ws.cell(row, 31).value = None
        if reg.get("valor_total") is not None:
            ws.cell(row, 50).value = reg["valor_total"]

    elif conc in ("NETZ", "COMERC", "SOU VAGALUME / COMERC"):
        dist_nome = "NETZ" if "NETZ" in conc else "COMERC"
        ws.cell(row, 17).value = "Injeção de energia renovável (compra)"
        ws.cell(row, 18).value = dist_nome
        ws.cell(row, 19).value = "Baixa Tensão_Convencional"
        ws.cell(row, 20).value = None
        ws.cell(row, 28).value = None
        ws.cell(row, 29).value = None
        ws.cell(row, 30).value = None
        if reg.get("kwh_injetado") is not None:
            ws.cell(row, 31).value = reg["kwh_injetado"]  # Col AE
        if reg.get("valor_total") is not None:
            ws.cell(row, 50).value = reg["valor_total"]   # Col AX

    else:
        # CEMIG (Baixa Tensão ou Alta Tensão)
        eh_at = reg.get("tarifa_modalidade", "").startswith("Alta Tensão") or unidade in UNIDADES_ALTA_TENSAO
        ws.cell(row, 18).value = "CEMIG"
        if eh_at:
            tarifa = reg.get("tarifa_modalidade") or UNIDADES_ALTA_TENSAO.get(unidade, {}).get("cemig_tarifa", "Alta Tensão_Verde")
            ws.cell(row, 17).value = "Mercado Livre Incentivado"
            ws.cell(row, 19).value = tarifa
            ws.cell(row, 28).value = None  # Col AB vazia na Alta Tensão
            if reg.get("kwh_hp") is not None:
                ws.cell(row, 29).value = reg["kwh_hp"]    # Col AC = Consumo HP [kWh]
            if reg.get("kwh_hfp") is not None:
                ws.cell(row, 30).value = reg["kwh_hfp"]   # Col AD = Consumo HFP [kWh]
        else:
            ws.cell(row, 17).value = "Mercado Cativo (GRID)"
            ws.cell(row, 19).value = "Baixa Tensão_Convencional"
            if reg.get("bandeira"):
                ws.cell(row, 20).value = reg["bandeira"]
            if reg.get("kwh_cativo") is not None:
                ws.cell(row, 28).value = reg["kwh_cativo"]  # Col AB = Consumo Cativo/B3 [kWh]
            ws.cell(row, 29).value = None
            ws.cell(row, 30).value = None

        if reg.get("valor_total") is not None:
            ws.cell(row, 50).value = reg["valor_total"]     # Col AX = Custo Total [R$]


def gerar_planilha_excel(
    registros: List[Dict[str, Any]],
    planilha_base_bytes: Optional[bytes] = None,
) -> bytes:
    """Atualiza a aba Controle_Energia mantendo todas as colunas, fórmulas e formatação originais."""
    if not planilha_base_bytes:
        raise ValueError("Envie a planilha modelo rg energia.xlsx para preencher no padrão Controle_Energia.")

    wb = openpyxl.load_workbook(io.BytesIO(planilha_base_bytes))
    ws = wb["Controle_Energia"] if "Controle_Energia" in wb.sheetnames else wb.active

    # Indexa linhas já existentes na aba Controle_Energia (ex.: Outubro/2026 nas linhas 767..850)
    indice_linhas: Dict[Tuple[str, str, str], int] = {}
    ultima_linha_preenchida = 3
    for r in range(4, ws.max_row + 1):
        if ws.cell(r, 3).value is not None:
            ultima_linha_preenchida = r
            indice_linhas[_chave_linha(ws, r)] = r

    ordenados = sorted(
        registros,
        key=lambda r: (r.get("ordem_mes", "9999-99"), r.get("unidade", "").upper(), r.get("concessionaria", "")),
    )

    for reg in ordenados:
        mes_str = (reg.get("mes_planilha") or "").strip().lower()
        unidade = (reg.get("unidade") or "").strip()
        conc = (reg.get("concessionaria") or "").strip().upper()
        if conc in ("ALUPAR", "ALUPAR / ACE"):
            conc = "ACE"
        elif "NETZ" in conc:
            conc = "NETZ"
        elif "COMERC" in conc or "VAGALUME" in conc:
            conc = "COMERC"

        row_alvo = indice_linhas.get((mes_str, unidade, conc))
        if row_alvo is None and conc in ("NETZ", "COMERC"):
            # Linhas pré-criadas podem estar com COMERC e mudar para NETZ (ou vice-versa)
            outro = "COMERC" if conc == "NETZ" else "NETZ"
            row_alvo = indice_linhas.get((mes_str, unidade, outro))

        if row_alvo is None:
            row_alvo = ultima_linha_preenchida + 1
            _copiar_estilo_linha(ws, ultima_linha_preenchida, row_alvo)
            ultima_linha_preenchida = row_alvo
            indice_linhas[(mes_str, unidade, conc)] = row_alvo

        _aplicar_registro_na_linha(ws, row_alvo, reg)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
