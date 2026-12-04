"""Extração de faturas de Geração Distribuída (NETZ / Sou Vagalume / COMERC)."""

import re
from typing import Any, Dict

from .extract import (
    inferir_nome_unidade,
    normalizar_referencia,
    parse_brl_number,
    ref_para_mes_ano_planilha,
    ref_para_ordem_cronologica,
)


def classificar_netz(texto: str) -> bool:
    """Retorna True se o documento pertencer à NETZ, Sou Vagalume ou COMERC."""
    t = texto.upper()
    return bool(
        re.search(r"\bNETZ\b|SOU\s+VAGALUME|\bCOMERC\b|ENERGIA\s+INJETADA\s+GD|CONS[ÓO]RCIO\s+DE\s+GERA[ÇC][ÃA]O", t)
    )


def parse_fatura_netz(texto: str, nome_arquivo: str = "") -> Dict[str, Any]:
    """Parser para boletos/demonstrativos NETZ e Sou Vagalume / COMERC."""
    t_up = texto.upper()
    conc = "NETZ" if "NETZ" in t_up else "COMERC"

    uc_match = re.search(
        r"(?:UC|Unidade\s+Consumidora|Instala[çc][ãa]o)\s*[:\-]?\s*(\d{10,13})",
        texto,
        re.IGNORECASE,
    )
    if not uc_match:
        uc_match = re.search(r"\b(\d{10,13})\b", texto)
    if not uc_match:
        uc_match = re.search(r"(\d{10,13})", nome_arquivo)

    uc_numerica = uc_match.group(1) if uc_match else ""
    unidade = inferir_nome_unidade(uc_numerica, nome_arquivo, texto)
    referencia = normalizar_referencia(texto, nome_arquivo)
    mes_planilha, ano_planilha = ref_para_mes_ano_planilha(referencia)

    venc_match = re.search(r"Vencimento\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", texto, re.IGNORECASE)
    vencimento = venc_match.group(1) if venc_match else ""

    kwh_match = re.search(
        r"(?:Energia\s+(?:Injetada|Compensada|Contratada)|Quantidade|Consumo\s+Injetado)\s*[:\-]?\s*([\d.,]+)\s*kWh",
        texto,
        re.IGNORECASE,
    )
    if not kwh_match:
        kwh_match = re.search(r"([\d.,]+)\s*kWh", texto, re.IGNORECASE)
    kwh_injetado = parse_brl_number(kwh_match.group(1)) if kwh_match else 0.0

    tot_match = re.search(
        r"(?:Valor\s+(?:Total|do\s+Documento|a\s+Pagar)|Total\s+a\s+Pagar)\s*[:\-]?\s*(?:R\$\s*)?([\d.,]+)",
        texto,
        re.IGNORECASE,
    )
    if not tot_match:
        tot_match = re.search(r"R\$\s*([\d.,]+)", texto)
    valor_total = parse_brl_number(tot_match.group(1)) if tot_match else 0.0

    return {
        "arquivo": nome_arquivo,
        "concessionaria": conc,
        "fonte_energia": "Injeção de energia renovável (compra)",
        "tarifa_modalidade": "Baixa Tensão_Convencional",
        "bandeira": None,
        "uc": uc_numerica,
        "uc_formatada": uc_numerica,
        "unidade": unidade,
        "referencia": referencia,
        "mes_planilha": mes_planilha,
        "ano_planilha": ano_planilha,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": "",
        "kwh_cativo": None,
        "kwh_hp": None,
        "kwh_hfp": None,
        "valor_cativo": None,
        "kwh_injetado": round(kwh_injetado, 2) if kwh_injetado else None,
        "valor_injetado": round(valor_total, 2) if valor_total else None,
        "outros_valores": None,
        "valor_total": round(valor_total, 2),
        "kwh_medido": round(kwh_injetado, 2) if kwh_injetado else None,
        "saldo_geracao": None,
        "tem_injecao": True,
        "observacao": "",
    }
