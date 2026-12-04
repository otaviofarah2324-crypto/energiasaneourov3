"""Extração de faturas de Geração Distribuída (NETZ / Sou Vagalume / COMERC)."""

import re
from typing import Any, Dict, List, Optional

from .extract import (
    inferir_nome_unidade,
    normalizar_referencia,
    parse_brl_number,
    ref_para_mes_ano_planilha,
    ref_para_ordem_cronologica,
)

# Padrões estritos no padrão brasileiro (ponto = milhar, vírgula = decimal; nunca '.' decimal)
_NUM_BR = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(?!\d)"
_MOEDA_BR = r"(?:\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})(?!\d)"
_UC_FORMATADA_RE = r"\b(\d{1,2}\.\d{3}\.\d{3}\.\d{3}-\d{2})\b"


def classificar_netz(texto: str) -> bool:
    """Retorna True se o documento pertencer à NETZ, Sou Vagalume ou COMERC."""
    t = (texto or "").upper()
    return bool(
        re.search(
            r"\bNETZ\b|SOU\s+VAGALUME|\bCOMERC\b|ENERGIA\s+INJETADA\s+(?:NETZ|GD)|CONS[ÓO]RCIO\s+DE\s+GERA[ÇC][ÃA]O",
            t,
        )
    )


def _extrair_uc_netz(texto: str, nome_arquivo: str = "") -> tuple[str, str, Optional[str]]:
    """Extrai (uc_numerica, uc_formatada, aviso_divergencia) sem confundir com Nº Cliente CEMIG ou boleto."""
    uc_formatada = ""
    uc_numerica = ""

    # 1. Padrão oficial NETZ: Nº INSTALAÇÃO CEMIG 6.676.824.018-07
    m = re.search(
        r"N[°ºo]\s*INSTALA[ÇC][ÃA]O\s*CEMIG\s*[:\-]?\s*(\d{1,2}\.\d{3}\.\d{3}\.\d{3}-\d{2}|\d{10,13})",
        texto,
        re.IGNORECASE,
    )
    if m:
        raw = m.group(1)
        uc_numerica = re.sub(r"\D", "", raw)
        uc_formatada = raw if "." in raw else uc_numerica

    # 2. Qualquer UC formatada no padrão XX.XXX.XXX.XXX-XX
    if not uc_numerica:
        m_fmt = re.search(_UC_FORMATADA_RE, texto)
        if m_fmt:
            uc_formatada = m_fmt.group(1)
            uc_numerica = re.sub(r"\D", "", uc_formatada)

    # 3. Rótulo explícito UC / Unidade Consumidora
    if not uc_numerica:
        m_uc = re.search(
            r"(?:\bUC\b|Unidade\s+Consumidora)\s*[:\-]?\s*(\d{10,13})",
            texto,
            re.IGNORECASE,
        )
        if m_uc:
            uc_numerica = m_uc.group(1)
            uc_formatada = uc_numerica

    # 4. Fallback pelo nome do arquivo (antes de arriscar números soltos do boleto)
    m_arq = re.search(r"(\d{10,13})", nome_arquivo or "")
    uc_arq = m_arq.group(1) if m_arq else ""

    if not uc_numerica and uc_arq:
        uc_numerica = uc_arq
        uc_formatada = uc_arq

    aviso = None
    if uc_numerica and uc_arq and uc_numerica != uc_arq:
        aviso = f"UC do arquivo ({uc_arq}) difere da UC da fatura ({uc_numerica})"

    return uc_numerica, uc_formatada, aviso


def _extrair_valor_linha_digitavel(texto: str) -> Optional[float]:
    """Lê os últimos 10 dígitos (valor em centavos) da linha digitável do boleto NETZ."""
    m = re.search(
        r"\d{5}\.\d{5}\s+\d{5}\.\d{6}\s+\d{5}\.\d{6,7}\s*\d{4}(\d{10})\b",
        texto,
    )
    if not m:
        return None
    centavos = int(m.group(1))
    return round(centavos / 100.0, 2) if centavos > 0 else None


def _extrair_referencia_netz(texto: str, nome_arquivo: str = "") -> str:
    """Prioriza 'MÊS DE REFERÊNCIA' (mesmo em cabeçalho tabular OCR) antes do gráfico 'Out/26'."""
    m = re.search(
        r"M[ÊE]S\s+DE\s+REFER[ÊE]NCIA(?:[^\n]*\n){1,3}?[^\n]*?\b([A-Z]{3}/\d{2,4})\b",
        texto,
    )
    if m:
        ref = normalizar_referencia(m.group(1), "")
        if ref:
            return ref
    return normalizar_referencia(texto, nome_arquivo)


def _extrair_vencimento_netz(texto: str) -> str:
    """Extrai a data de vencimento (mesmo quando o cabeçalho OCR fica em colunas horizontais)."""
    m = re.search(r"VENCIMENTO\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", texto, re.IGNORECASE)
    if m:
        return m.group(1)
    m_col = re.search(
        r"VENCIMENTO[^\n]*\n[^\n]*?(\d{2}/\d{2}/\d{4})",
        texto,
        re.IGNORECASE,
    )
    return m_col.group(1) if m_col else ""


def _extrair_consumo_injetado(
    bloco_det: str,
    tarifa_kwh: Optional[float],
    valor_energia: Optional[float],
) -> Optional[float]:
    """Extrai kWh injetado da tabela DETALHAMENTO DA FATURA (layouts horizontal e vertical OCR)."""
    # 1. Layout horizontal: "ENERGIA INJETADA NETZ kWh 10.180,00 ..."
    m_horiz = re.search(
        rf"ENERGIA\s+INJETADA(?:\s+NETZ)?[^\n]*?\bkWh\b\s*({_NUM_BR})",
        bloco_det,
        re.IGNORECASE,
    )
    if m_horiz:
        val = parse_brl_number(m_horiz.group(1))
        if val > 0:
            return round(val, 2)

    # 2. Layout vertical/colunar OCR: "QUANTIDADE\n2.943,00"
    m_qtd = re.search(
        rf"\bQUANTIDADE\b\s*({_NUM_BR})",
        bloco_det,
        re.IGNORECASE,
    )
    if m_qtd:
        val = parse_brl_number(m_qtd.group(1))
        if val > 0:
            return round(val, 2)

    # 3. Layout COMERC / Vagalume: "Energia Injetada/Compensada: 1.234,00 kWh"
    m_comerc = re.search(
        rf"(?:Energia\s+(?:Injetada|Compensada|Contratada)|Quantidade|Consumo\s+Injetado)\s*[:\-]?\s*({_NUM_BR})\s*kWh",
        bloco_det,
        re.IGNORECASE,
    )
    if m_comerc:
        val = parse_brl_number(m_comerc.group(1))
        if val > 0:
            return round(val, 2)

    # 4. Fallback matemático: Valor Bruto / Tarifa
    if tarifa_kwh and valor_energia and tarifa_kwh > 0:
        calc = round(valor_energia / tarifa_kwh, 2)
        if calc > 0:
            return calc

    return None


def _extrair_valor_total_netz(
    texto_sanitizado: str,
    bloco_det: str,
    obs: List[str],
) -> Optional[float]:
    """Extrai o valor líquido a pagar sem confundir com UC, tarifa, valor bruto ou economia 12m."""
    candidatos_pagar: List[float] = []

    # 1a. "VALOR A PAGAR" seguido diretamente de R$ X.XXX,XX (topo e canhoto PIX)
    for m in re.finditer(
        rf"VALOR\s+A\s+PAGAR\s*[:\-]?\s*R\$\s*({_MOEDA_BR})",
        texto_sanitizado,
        re.IGNORECASE,
    ):
        v = parse_brl_number(m.group(1))
        if v > 0:
            candidatos_pagar.append(round(v, 2))

    # 1b. Cabeçalho OCR horizontal: "MES DE REFERENCIA ... VENCIMENTO ... VALOR A PAGAR\nOUT/26 27/11/2026 R$ 3.067,49"
    for m in re.finditer(
        rf"VALOR\s+A\s+PAGAR[^\n]*\n[^\n]*?R\$\s*({_MOEDA_BR})",
        texto_sanitizado,
        re.IGNORECASE,
    ):
        v = parse_brl_number(m.group(1))
        if v > 0:
            candidatos_pagar.append(round(v, 2))

    # 2. "TOTAL CLIENTE NETZ" / "Total a Pagar" na tabela de detalhamento
    tot_tabela: Optional[float] = None
    m_tot_cli = re.search(
        rf"(?:TOTAL\s+CLIENTE\s+NETZ|Total\s+a\s+Pagar|Valor\s+(?:Total|do\s+Documento))\s*[:\-]?\s*R\$\s*({_MOEDA_BR})",
        bloco_det,
        re.IGNORECASE,
    )
    if m_tot_cli:
        v = parse_brl_number(m_tot_cli.group(1))
        if v > 0:
            tot_tabela = round(v, 2)
    elif re.search(r"TOTAL\s+CLIENTE\s+NETZ", bloco_det, re.IGNORECASE):
        # Layout vertical OCR: TOTAL CLIENTE NETZ fica na coluna esquerda e o último R$ do bloco é o total líquido
        moedas_bloco = [
            round(parse_brl_number(m.group(1)), 2)
            for m in re.finditer(rf"(?<!-\s)(?<!-)R\$\s*({_MOEDA_BR})", bloco_det, re.IGNORECASE)
        ]
        moedas_bloco = [v for v in moedas_bloco if v > 0]
        if moedas_bloco:
            tot_tabela = moedas_bloco[-1]

    # 3. Linha digitável do boleto
    valor_boleto = _extrair_valor_linha_digitavel(texto_sanitizado)

    unicos_pagar = list(dict.fromkeys(candidatos_pagar))
    if len(unicos_pagar) > 1:
        obs.append(
            "Valor a pagar diverge entre os campos da fatura ("
            + ", ".join(f"R$ {v:.2f}" for v in unicos_pagar)
            + ")"
        )
        if valor_boleto and valor_boleto in unicos_pagar:
            return valor_boleto
        if tot_tabela and tot_tabela in unicos_pagar:
            return tot_tabela
        return unicos_pagar[0]

    if unicos_pagar:
        return unicos_pagar[0]
    if tot_tabela is not None:
        return tot_tabela
    if valor_boleto is not None:
        return valor_boleto

    return None


def parse_fatura_netz(texto: str, nome_arquivo: str = "") -> Dict[str, Any]:
    """Parser para boletos/demonstrativos NETZ e Sou Vagalume / COMERC."""
    t_up = (texto or "").upper()
    conc = "NETZ" if "NETZ" in t_up else "COMERC"
    obs: List[str] = []

    uc_numerica, uc_formatada, aviso_uc = _extrair_uc_netz(texto, nome_arquivo)
    if aviso_uc:
        obs.append(aviso_uc)

    # Remove UCs formatadas (ex: 6.676.824.018-07) e Nº Cliente CEMIG do texto antes de extrair números
    texto_sanitizado = re.sub(_UC_FORMATADA_RE, " [UC] ", texto or "")
    texto_sanitizado = re.sub(
        r"(N[°ºo]\s*CLIENTE\s*CEMIG\s*[:\-]?\s*)\d{8,13}",
        r"\1[CLIENTE]",
        texto_sanitizado,
        flags=re.IGNORECASE,
    )

    unidade = inferir_nome_unidade(uc_numerica, nome_arquivo, texto_sanitizado)
    referencia = _extrair_referencia_netz(texto_sanitizado, nome_arquivo)
    mes_planilha, ano_planilha = ref_para_mes_ano_planilha(referencia)
    vencimento = _extrair_vencimento_netz(texto_sanitizado)

    m_fat = re.search(
        r"N[°ºo]\s*(?:DA\s+)?FATURA(?:\s+NETZ)?\s*[:\-]?\s*(\d{5,12})",
        texto_sanitizado,
        re.IGNORECASE,
    )
    fatura_netz = m_fat.group(1) if m_fat else ""

    m_end = re.search(
        r"Endere[çc]o\s*:\s*(.+?)\s*(?:Cidade/UF\s*:|CEP\s*:|\n)",
        texto_sanitizado,
        re.IGNORECASE | re.DOTALL,
    )
    endereco = " ".join(m_end.group(1).split()) if m_end else ""

    # Isola o bloco central da tabela de faturamento (ignora economia 12m e gráfico histórico)
    m_det = re.search(
        r"DETALHAMENTO\s+DA\s+FATURA(.*?)(?:Informa[çc][õo]es\s+Gerais|Voc[êe]\s+economizou|Hist[óo]rico\s+de\s+Economia|PAGAMENTO\s+VIA\s+PIX|$)",
        texto_sanitizado,
        re.IGNORECASE | re.DOTALL,
    )
    bloco_det = m_det.group(1) if m_det else texto_sanitizado

    # Tarifa e valor bruto da energia injetada (para validação cruzada)
    tarifa_kwh: Optional[float] = None
    valor_energia: Optional[float] = None
    m_item = re.search(
        rf"ENERGIA\s+INJETADA(?:\s+NETZ)?[^\n]*?\bkWh\b\s*(?:{_NUM_BR})\s*R\$\s*(\d+,\d{{4,6}})\s*R\$\s*({_MOEDA_BR})",
        bloco_det,
        re.IGNORECASE,
    )
    if m_item:
        tarifa_kwh = round(parse_brl_number(m_item.group(1)), 5)
        valor_energia = round(parse_brl_number(m_item.group(2)), 2)
    else:
        m_tar = re.search(r"\bTARIFA\b\s*R\$\s*(\d+,\d{4,6})", bloco_det, re.IGNORECASE)
        m_val = re.search(
            rf"VALOR\s*\(R\$\)\s*(?:R\$\s*\d+,\d{{4,6}}\s*)?R\$\s*({_MOEDA_BR})",
            bloco_det,
            re.IGNORECASE,
        )
        if m_tar:
            tarifa_kwh = round(parse_brl_number(m_tar.group(1)), 5)
        if m_val:
            valor_energia = round(parse_brl_number(m_val.group(1)), 2)

    saldos_anteriores: Optional[float] = None
    m_saldo = re.search(rf"SALDOS\s+ANTERIORES\s*R\$\s*({_MOEDA_BR})", bloco_det, re.IGNORECASE)
    if m_saldo:
        saldos_anteriores = round(parse_brl_number(m_saldo.group(1)), 2)
        if saldos_anteriores > 0:
            obs.append(f"Inclui Saldos Anteriores de R$ {saldos_anteriores:.2f}".replace(".", ","))

    kwh_injetado = _extrair_consumo_injetado(bloco_det, tarifa_kwh, valor_energia)
    valor_total = _extrair_valor_total_netz(texto_sanitizado, bloco_det, obs)

    # Desconto (explícito com sinal '-' ou calculado pela diferença quando o OCR omite/corrompe a linha laranja)
    valor_desconto: Optional[float] = None
    desconto_pct: Optional[float] = None
    desconto_calculado = False
    m_desc = re.search(
        rf"DESCONTO\s+PLANO\s+CLIENTE\s+NETZ\s*(\d+(?:,\d+)?)%[^\n]*?-\s*R\$\s*({_MOEDA_BR})",
        bloco_det,
        re.IGNORECASE,
    )
    if m_desc:
        desconto_pct = round(parse_brl_number(m_desc.group(1)), 2)
        valor_desconto = round(parse_brl_number(m_desc.group(2)), 2)
    elif valor_energia and valor_total is not None:
        diff = round(valor_energia + (saldos_anteriores or 0.0) - valor_total, 2)
        if diff > 0:
            valor_desconto = diff
            desconto_pct = round((diff / valor_energia) * 100.0, 2)
            desconto_calculado = True

    # Auditoria kWh x tarifa
    if kwh_injetado and tarifa_kwh and valor_energia:
        esperado = round(kwh_injetado * tarifa_kwh, 2)
        if abs(esperado - valor_energia) > max(1.0, valor_energia * 0.02):
            obs.append(
                f"Conferir kWh injetado: kWh x tarifa (R$ {esperado:.2f}) diverge de R$ {valor_energia:.2f}"
            )

    if kwh_injetado is None:
        obs.append("Consumo injetado (kWh) não identificado")
    if valor_total is None:
        obs.append("Valor total não identificado")

    return {
        "arquivo": nome_arquivo,
        "concessionaria": conc,
        "fonte_energia": "Injeção de energia renovável (compra)",
        "tarifa_modalidade": "Baixa Tensão_Convencional",
        "bandeira": None,
        "uc": uc_numerica,
        "uc_formatada": uc_formatada,
        "unidade": unidade,
        "referencia": referencia,
        "mes_planilha": mes_planilha,
        "ano_planilha": ano_planilha,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": endereco,
        "fatura_netz": fatura_netz,
        "kwh_cativo": None,
        "kwh_hp": None,
        "kwh_hfp": None,
        "valor_cativo": None,
        "kwh_injetado": kwh_injetado,
        "valor_injetado": None,
        "outros_valores": None,
        "valor_total": valor_total,
        "valor_energia": valor_energia,
        "valor_desconto": valor_desconto,
        "desconto_pct": desconto_pct,
        "desconto_calculado": desconto_calculado,
        "tarifa_kwh": tarifa_kwh,
        "saldos_anteriores": saldos_anteriores,
        "kwh_medido": None,
        "saldo_geracao": None,
        "tem_injecao": True,
        "observacao": "; ".join(obs),
    }
