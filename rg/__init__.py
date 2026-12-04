"""Pacote rg - Extração de faturas e atualização da planilha Controle_Energia (SANEOURO)."""

from .config import (
    CONCESSIONARIA_ALUPAR,
    CONCESSIONARIA_NETZ,
    MESES_NUM,
    MESES_PLANILHA,
    MESES_PT,
    UC_PARA_UNIDADE,
    UNIDADES_ALTA_TENSAO,
)
from .extract import (
    detectar_concessionaria,
    extrair_texto_pdf,
    inferir_nome_unidade,
    normalizar_referencia,
    ocr_pdf,
    parse_brl_number,
    parse_fatura_cemig,
    processar_arquivos_upload,
    processar_pdf_bytes,
    ref_para_mes_ano_planilha,
    ref_para_ordem_cronologica,
)
from .planilha import gerar_planilha_excel

__all__ = [
    "CONCESSIONARIA_ALUPAR",
    "CONCESSIONARIA_NETZ",
    "MESES_NUM",
    "MESES_PLANILHA",
    "MESES_PT",
    "UC_PARA_UNIDADE",
    "UNIDADES_ALTA_TENSAO",
    "detectar_concessionaria",
    "extrair_texto_pdf",
    "gerar_planilha_excel",
    "inferir_nome_unidade",
    "normalizar_referencia",
    "ocr_pdf",
    "parse_brl_number",
    "parse_fatura_cemig",
    "processar_arquivos_upload",
    "processar_pdf_bytes",
    "ref_para_mes_ano_planilha",
    "ref_para_ordem_cronologica",
]
