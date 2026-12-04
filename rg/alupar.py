"""Extração de faturas de Mercado Livre Incentivado (ALUPAR / ACE)."""

import re
from typing import Any, Dict

from .config import CONCESSIONARIA_ALUPAR, UNIDADES_ALTA_TENSAO
from .extract import (
    inferir_nome_unidade,
    normalizar_referencia,
    parse_brl_number,
    ref_para_mes_ano_planilha,
    ref_para_ordem_cronologica,
)


def classificar_documento(texto: str) -> bool:
    """Retorna True se o documento for uma fatura/nota da Alupar ou ACE."""
    t = texto.upper()
    return bool(
        re.search(
            r"\bALUPAR\b|\bACE\s+COMERCIALIZADORA\b|ALUPAR\s+INVESTIMENTO|MERCADO\s+LIVRE\s+DE\s+ENERGIA",
            t,
        )
    )


def parse_fatura_alupar(texto: str, nome_arquivo: str = "") -> Dict[str, Any]:
    """Parser para faturas/notas fiscais ALUPAR / ACE (Mercado Livre Incentivado)."""
    uc_match = re.search(
        r"(?:UC|Unidade\s+Consumidora|Ponto\s+de\s+Medi[çc][ãa]o|C[óo]digo\s+UC)\s*[:\-]?\s*(30\d{8}|\d{10,13})",
        texto,
        re.IGNORECASE,
    )
    if not uc_match:
        uc_match = re.search(r"\b(30\d{8})\b", texto)
    if not uc_match:
        uc_match = re.search(r"(30\d{8}|\d{10,13})", nome_arquivo)

    uc_numerica = uc_match.group(1) if uc_match else ""
    unidade = inferir_nome_unidade(uc_numerica, nome_arquivo, texto)
    referencia = normalizar_referencia(texto, nome_arquivo)
    mes_planilha, ano_planilha = ref_para_mes_ano_planilha(referencia)

    venc_match = re.search(r"Vencimento\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", texto, re.IGNORECASE)
    vencimento = venc_match.group(1) if venc_match else ""

    tot_match = re.search(
        r"(?:Valor\s+Total\s+(?:da\s+Nota|a\s+Pagar)|Total\s+L[íi]quido|Valor\s+do\s+Documento)\s*[:\-]?\s*(?:R\$\s*)?([\d.,]+)",
        texto,
        re.IGNORECASE,
    )
    if not tot_match:
        tot_match = re.search(r"R\$\s*([\d.,]+)", texto)
    valor_total = parse_brl_number(tot_match.group(1)) if tot_match else 0.0

    tarifa = UNIDADES_ALTA_TENSAO.get(unidade, {}).get("ace_tarifa", "Alta Tensão_Verde")

    return {
        "arquivo": nome_arquivo,
        "concessionaria": CONCESSIONARIA_ALUPAR,
        "fonte_energia": "Mercado Livre Incentivado",
        "tarifa_modalidade": tarifa,
        "bandeira": "Vermelha2",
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
        "kwh_injetado": None,
        "valor_injetado": None,
        "outros_valores": None,
        "valor_total": round(valor_total, 2),
        "kwh_medido": None,
        "saldo_geracao": None,
        "tem_injecao": False,
        "observacao": "",
    }
