"""Geração e atualização da planilha Excel de controle de energia SANEOURO."""

import io
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


COLUNAS_PADRAO = [
    "Mês Ref.",
    "Unidade",
    "UC",
    "Concessionária",
    "Vencimento",
    "Consumo Medido (kWh)",
    "Consumo Cativo (kWh)",
    "Valor Cativo / Disp. (R$)",
    "Energia Injetada / GD (kWh)",
    "Valor GD Líquido (R$)",
    "CIP / Outros (R$)",
    "Valor Total Fatura (R$)",
    "Saldo Geração (kWh)",
    "Endereço",
    "Arquivo",
    "Observação",
]


def gerar_planilha_excel(
    registros: List[Dict[str, Any]],
    planilha_base_bytes: Optional[bytes] = None,
) -> bytes:
    """Cria ou atualiza planilha Excel agrupada cronologicamente por mês e ordenada alfabeticamente por unidade."""
    if planilha_base_bytes:
        wb = openpyxl.load_workbook(io.BytesIO(planilha_base_bytes))
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Controle Energia"

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    zebra_fill = PatternFill(start_color="F4F7FA", end_color="F4F7FA", fill_type="solid")
    thin_side = Side(style="thin", color="D9D9D9")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Cabeçalho se planilha nova
    if ws.max_row == 1 and ws.cell(1, 1).value is None:
        for col_idx, titulo in enumerate(COLUNAS_PADRAO, start=1):
            cell = ws.cell(1, col_idx, titulo)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border
        ws.row_dimensions[1].height = 24
        ws.freeze_panes = "A2"

    # Ordena registros: cronológico por mês, alfabético por unidade
    ordenados = sorted(
        registros,
        key=lambda r: (r.get("ordem_mes", "9999-99"), r.get("unidade", "").upper(), r.get("uc", "")),
    )

    start_row = ws.max_row + 1
    for idx, reg in enumerate(ordenados):
        row_num = start_row + idx
        valores = [
            reg.get("referencia", ""),
            reg.get("unidade", ""),
            reg.get("uc_formatada") or reg.get("uc", ""),
            reg.get("concessionaria", ""),
            reg.get("vencimento", ""),
            reg.get("kwh_medido", 0.0),
            reg.get("kwh_cativo", 0.0),
            reg.get("valor_cativo", 0.0),
            reg.get("kwh_injetado", 0.0),
            reg.get("valor_injetado", 0.0),
            reg.get("outros_valores", 0.0),
            reg.get("valor_total", 0.0),
            reg.get("saldo_geracao", 0.0),
            reg.get("endereco", ""),
            reg.get("arquivo", ""),
            reg.get("observacao", ""),
        ]
        for col_idx, val in enumerate(valores, start=1):
            cell = ws.cell(row_num, col_idx, val)
            cell.border = border
            if idx % 2 == 1:
                cell.fill = zebra_fill
            if col_idx in (6, 7, 9, 13):
                cell.number_format = "#,##0.00"
            elif col_idx in (8, 10, 11, 12):
                cell.number_format = "R$ #,##0.00"

    # Ajuste de largura de colunas
    for col_idx in range(1, len(COLUNAS_PADRAO) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws.cell(r, col_idx).value or "")) for r in range(1, ws.max_row + 1)),
            default=12,
        )
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 14), 45)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
