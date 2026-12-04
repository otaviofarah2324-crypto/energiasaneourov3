"""Faturas ALUPAR / ACE Comercializadora (mercado livre de energia): um registro por pasta/unidade.

Cada unidade chega como um pacote, normalmente uma pasta com 4 arquivos:
  Fatura.pdf     cobrança da ALUP: UC, contrato, vencimento, valor a pagar, mês de consumo
  Relatorio.pdf  relatório de faturamento da ACE: montante (MWh), ponta/fora ponta, demanda, economia
  NF.xml         NF-e: valores, ICMS ST, nº da nota, vencimento e endereço da UC (campo infCpl)
  DANFE.pdf      a mesma NF-e em PDF; é reconhecido, mas não é lido (o NF.xml já traz tudo)

Regra de negócio: a linha ALUPAR/ACE leva SOMENTE o valor total (R$). Nenhum campo de consumo
(kWh/MWh, cativo, injetado, saldo) nem de composição de valor é preenchido: o consumo da unidade vem
da fatura CEMIG correspondente (mesma UC e mesmo mês), que tem a sua própria linha. Os MWh da
ALUPAR/ACE não são usados.

Fontes e prioridade de cada campo:
  valor_total  Fatura ("Total a Pagar", é o valor do boleto)  >  NF.xml
  vencimento   NF.xml (ano com 4 dígitos)  >  Fatura
  referência   Relatório (sempre traz o mês de consumo com ano)  >  Fatura (ano inferido pela data da nota)
  endereço     NF.xml (infCpl); o "Endereço da UC" da Fatura é o endereço de cobrança, não o da UC

A unidade vem de UC_PARA_UNIDADE (nome SNO_ da coluna C de Controle_Energia). Se a UC não estiver
cadastrada, usa o nome da pasta com prefixo SNO_ e avisa na observação.

Divergências entre as fontes não bloqueiam a leitura: vão para o campo "observacao".
"""

import re
import unicodedata
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from .config import (
    CONCESSIONARIA_ALUPAR,
    MESES_NUM,
    MESES_PT,
    UC_PARA_UNIDADE,
    UNIDADES_ALTA_TENSAO,
    normalizar_nome_unidade,
)
from .extract import parse_brl_number, ref_para_mes_ano_planilha, ref_para_ordem_cronologica

# Nomes de mês por extenso (JANEIRO, MARÇO...), do mais longo para o mais curto
_MESES_EXTENSO = "|".join(sorted((k for k in MESES_NUM if len(k) > 3), key=len, reverse=True))
_MESES_ABREV = "|".join(sorted((k for k in MESES_NUM if len(k) == 3), key=len, reverse=True))


# ---------------------------------------------------------------- identificação

def papel_do_arquivo(nome: str) -> Optional[str]:
    """Papel de um arquivo do pacote pelo nome: fatura, relatorio, danfe, xml (ou None)."""
    base = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    if base.endswith(".xml"):
        return "xml"
    if not base.endswith(".pdf"):
        return None
    for papel, marca in (("fatura", "fatura"), ("relatorio", "relat"), ("danfe", "danfe")):
        if marca in base:
            return papel
    return None


def classificar_documento(texto: str) -> Optional[str]:
    """Reconhece pelo conteúdo um documento ALUPAR/ACE: 'fatura', 'relatorio', 'danfe' ou None."""
    if not texto:
        return None
    if re.search(r"Relat[óo]rio\s+de\s+Faturamento", texto, re.I) and re.search(
        r"\bACE\s+Comercializadora", texto, re.I
    ):
        return "relatorio"
    if re.search(r"C[óo]digo\s+da\s+UC", texto, re.I) and re.search(r"\bALUP\b|alup\.io", texto, re.I):
        return "fatura"
    if re.search(r"\bDANFE\b", texto) and re.search(r"ACE\s+COMERCIALIZADORA", texto, re.I):
        return "danfe"
    return None


# ---------------------------------------------------------------- utilidades

def _data_br(valor: str) -> str:
    """'11/12/26' ou '2026-12-11' -> '11/12/2026'. Retorna '' se não reconhecer."""
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", valor or "")
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    m = re.match(r"\s*(\d{2})/(\d{2})/(\d{2,4})", valor or "")
    if m:
        ano = int(m.group(3))
        ano = ano + 2000 if ano < 100 else ano
        return f"{m.group(1)}/{m.group(2)}/{ano}"
    return ""


def _mes_num(texto_mes: str) -> int:
    t = (texto_mes or "").strip().upper()
    return MESES_NUM.get(t) or MESES_NUM.get(t[:3]) or 0


def _montar_ref(mes: int, ano: int) -> str:
    return f"{MESES_PT[mes]}/{ano}" if mes in MESES_PT and ano else ""


def _inferir_ano(mes_consumo: int, data_br: str) -> int:
    """Ano do mês de consumo a partir de uma data posterior (emissão da nota ou vencimento)."""
    m = re.match(r"\d{2}/(\d{2})/(\d{4})", data_br or "")
    if not m or not mes_consumo:
        return 0
    mes_data, ano_data = int(m.group(1)), int(m.group(2))
    return ano_data if mes_consumo <= mes_data else ano_data - 1


def _num(valor: Optional[str]) -> float:
    try:
        return float(valor) if valor not in (None, "") else 0.0
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- Fatura.pdf

def parse_fatura_alupar(texto: str) -> Dict[str, Any]:
    """Lê a Fatura.pdf da ALUP."""
    d: Dict[str, Any] = {}

    m = re.search(r"C[óo]digo\s+da\s+UC\s*:\s*(\d{6,})", texto, re.I)
    d["uc"] = m.group(1) if m else ""

    m = re.search(r"C[óo]digo\s+de\s+contrato\s*:\s*(\S+)", texto, re.I)
    d["contrato"] = m.group(1) if m else ""

    # "11/12/26 R$ 26.003,99" (vencimento e valor a pagar)
    m = re.search(r"(\d{2}/\d{2}/\d{2,4})\s+R\$\s*([\d.,]+)", texto)
    d["vencimento"] = _data_br(m.group(1)) if m else ""
    valor_linha = parse_brl_number(m.group(2)) if m else 0.0

    m = re.search(r"Total\s+a\s+Pagar\s*:?\s*R\$\s*([\d.,]+)", texto, re.I)
    d["valor_total"] = parse_brl_number(m.group(1)) if m else valor_linha

    m = re.search(r"R\$\s*([\d.,]+)\s*-\s*com\s+ICMS", texto, re.I)
    d["valor_com_icms"] = parse_brl_number(m.group(1)) if m else 0.0
    m = re.search(r"R\$\s*([\d.,]+)\s*-\s*sem\s+ICMS", texto, re.I)
    d["valor_sem_icms"] = parse_brl_number(m.group(1)) if m else 0.0

    # "Outubro 108,2 MWh" (mês de consumo e consumo total, arredondado)
    m = re.search(rf"\b({_MESES_EXTENSO})\s+([\d.,]+)\s*MWh", texto, re.I)
    d["mes_consumo"] = _mes_num(m.group(1)) if m else 0
    d["mwh"] = parse_brl_number(m.group(2)) if m else 0.0
    return d


# ---------------------------------------------------------------- Relatorio.pdf

def parse_relatorio_ace(texto: str) -> Dict[str, Any]:
    """Lê o Relatorio.pdf (Relatório de Faturamento da ACE)."""
    d: Dict[str, Any] = {}

    m = re.search(r"C[óo]digo\s*:\s*(\d{6,})", texto, re.I)
    d["uc"] = m.group(1) if m else ""

    # "Mês: out-2026"; se o rótulo não vier junto, usa o "out-2026" do cabeçalho
    m = re.search(r"M[êe]s\s*:\s*([A-Za-zçÇ]{3,9})\s*[-/]\s*(20\d{2})", texto, re.I) or re.search(
        rf"\b({_MESES_ABREV})\s*-\s*(20\d{{2}})\b", texto, re.I
    )
    d["mes_consumo"] = _mes_num(m.group(1)) if m else 0
    d["ano_consumo"] = int(m.group(2)) if m else 0

    m = re.search(r"\bID\s*:\s*(\d+)", texto)
    d["id_faturamento"] = m.group(1) if m else ""

    m = re.search(r"([\d.,]+)\s*/\s*MWh\s+Montante\s+de\s+Energia\s+Faturado", texto, re.I)
    d["mwh"] = parse_brl_number(m.group(1)) if m else 0.0

    m = re.search(r"Estrutura\s+Tarif[áa]ria\s*:\s*([A-Za-zÀ-ú]+)", texto, re.I)
    d["estrutura_tarifaria"] = m.group(1).upper() if m else ""

    m = re.search(r"TUSD\s+Encargos\s+P\s+([\d.,]+)\s*MWh", texto, re.I)
    d["mwh_ponta"] = parse_brl_number(m.group(1)) if m else 0.0
    m = re.search(r"TUSD\s+Encargos\s+FP\s+([\d.,]+)\s*MWh", texto, re.I)
    d["mwh_fora_ponta"] = parse_brl_number(m.group(1)) if m else 0.0
    m = re.search(r"TUSD\s+Demanda\s+FP\s+([\d.,]+)\s*kW", texto, re.I)
    d["demanda_kw"] = parse_brl_number(m.group(1)) if m else 0.0

    m = re.search(r"Economia\s+([\d.,]+)\s*\(\s*([\d.,]+)\s*%\s*\)", texto, re.I)
    d["economia"] = parse_brl_number(m.group(1)) if m else 0.0
    d["economia_pct"] = parse_brl_number(m.group(2)) if m else 0.0
    return d


# ---------------------------------------------------------------- NF.xml

def _uc_endereco_infcpl(inf_cpl: str) -> tuple:
    """Extrai (UC, endereço) do infCpl. Variações vistas: 'No UC 123… END.', 'N. UC 123… END.',
    'No 123… END.' (sem a palavra UC) e 'Saneouro - N. UC 123… END.'."""
    m = re.search(
        r"\bN(?:o|\.|º|°)?\s*(?:UC\s*)?(\d{8,14})\s+(.+?)\s*\.?\s*(?:\||$)", inf_cpl or "", re.I | re.S
    )
    if not m:
        return "", ""
    return m.group(1), re.sub(r"\s+", " ", m.group(2)).strip(" .-")


def parse_nfe_xml(xml_bytes: bytes) -> Dict[str, Any]:
    """Lê o NF.xml (NF-e). Retorna {} se o arquivo não for um XML válido."""
    if not xml_bytes:
        return {}
    maiusculo = xml_bytes.upper()
    if b"<!DOCTYPE" in maiusculo or b"<!ENTITY" in maiusculo:  # arquivo enviado pelo usuário: sem DTD/entidades
        return {}
    try:
        raiz = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return {}
    for el in raiz.iter():  # remove o namespace da NF-e
        if isinstance(el.tag, str):
            el.tag = el.tag.rsplit("}", 1)[-1]

    def txt(caminho: str) -> str:
        el = raiz.find(caminho)
        return (el.text or "").strip() if el is not None and el.text else ""

    itens = raiz.findall(".//det/prod")
    mwh = sum(_num((p.findtext("qCom") or "")) for p in itens if (p.findtext("uCom") or "").upper() == "MWH")
    uc, endereco = _uc_endereco_infcpl(txt(".//infAdic/infCpl"))

    return {
        "nota_fiscal": txt(".//ide/nNF"),
        "emissao": _data_br(txt(".//ide/dhEmi")),
        "emitente": txt(".//emit/xNome"),
        "mwh": mwh,
        "preco_mwh": _num(itens[0].findtext("vUnCom")) if itens else 0.0,
        "valor_sem_icms": _num(txt(".//ICMSTot/vProd")),
        "icms_st": _num(txt(".//ICMSTot/vST")),
        "valor_nf": _num(txt(".//ICMSTot/vNF")),
        "vencimento": _data_br(txt(".//cobr/dup/dVenc")),
        "uc": uc,
        "endereco": endereco,
    }


# ---------------------------------------------------------------- registro final

def montar_registro_alupar(
    fatura_txt: str,
    relatorio_txt: str,
    xml_bytes: Optional[bytes],
    pasta: str,
    arquivo: str,
) -> Dict[str, Any]:
    """Junta Fatura + Relatório + NF.xml de uma unidade em um registro no formato do app.

    pasta: nome da pasta da unidade no ZIP (vira o nome da unidade quando a UC não está em UC_PARA_UNIDADE).
    arquivo: caminho da Fatura/Relatório dentro do ZIP (aparece na coluna "Arquivo").
    """
    fat = parse_fatura_alupar(fatura_txt) if fatura_txt else {}
    rel = parse_relatorio_ace(relatorio_txt) if relatorio_txt else {}
    nfe = parse_nfe_xml(xml_bytes) if xml_bytes else {}

    obs: List[str] = []
    ausentes = []
    if not fatura_txt:
        ausentes.append("Fatura")
    if not relatorio_txt:
        ausentes.append("Relatório")
    if not xml_bytes:
        ausentes.append("NF.xml")
    elif not nfe:
        obs.append("NF.xml ilegível")
    if ausentes:
        obs.append("Não enviado(s): " + ", ".join(ausentes))

    # UC
    ucs = {"Fatura": fat.get("uc"), "Relatório": rel.get("uc"), "NF.xml": nfe.get("uc")}
    ucs = {k: v for k, v in ucs.items() if v}
    uc = fat.get("uc") or rel.get("uc") or nfe.get("uc") or ""
    if len(set(ucs.values())) > 1:
        obs.append("UC diverge entre os arquivos (" + "; ".join(f"{k}: {v}" for k, v in ucs.items()) + ")")

    # Valor total (o da Fatura é o do boleto)
    valor_total = fat.get("valor_total") or nfe.get("valor_nf") or 0.0
    if fat.get("valor_total") and nfe.get("valor_nf") and abs(fat["valor_total"] - nfe["valor_nf"]) > 0.01:
        obs.append(f"Valor da Fatura (R$ {fat['valor_total']:.2f}) difere da NF (R$ {nfe['valor_nf']:.2f})")

    # Vencimento
    vencimento = nfe.get("vencimento") or fat.get("vencimento") or ""
    if nfe.get("vencimento") and fat.get("vencimento") and nfe["vencimento"] != fat["vencimento"]:
        obs.append(f"Vencimento da Fatura ({fat['vencimento']}) difere da NF ({nfe['vencimento']})")

    # Referência: o Relatório da ACE sempre traz o mês (e o ano) de consumo e é a fonte principal.
    mes = rel.get("mes_consumo") or fat.get("mes_consumo") or 0
    if rel.get("mes_consumo") and fat.get("mes_consumo") and rel["mes_consumo"] != fat["mes_consumo"]:
        obs.append("Mês de consumo diverge entre Fatura e Relatório (valeu o do Relatório)")
    ano = rel.get("ano_consumo") or _inferir_ano(mes, nfe.get("emissao") or vencimento)
    referencia = _montar_ref(mes, ano)
    if referencia and not (rel.get("mes_consumo") and rel.get("ano_consumo")):
        obs.append("Referência inferida da Fatura (sem Relatório)")

    if not referencia:
        obs.append("Mês de referência não identificado")
    if not valor_total:
        obs.append("Valor total não identificado")
    if not uc:
        obs.append("UC não identificada")

    unidade = UC_PARA_UNIDADE.get(uc, "")
    if not unidade:
        nome_pasta = (pasta or "").strip()
        unidade = normalizar_nome_unidade(nome_pasta) or (
            (nome_pasta if nome_pasta.startswith("SNO_") else f"SNO_{nome_pasta}") if nome_pasta else (
                f"UC {uc}" if uc else ""
            )
        )
        obs.append(f"UC {uc or '?'} não cadastrada em UC_PARA_UNIDADE: conferir o nome da unidade")

    # Modalidade: o Relatório traz a estrutura tarifária; confere com o cadastro de Alta Tensão
    tarifa_cadastro = UNIDADES_ALTA_TENSAO.get(unidade, {}).get("ace_tarifa", "Alta Tensão_Verde")
    estrutura = rel.get("estrutura_tarifaria", "")
    if estrutura in ("AZUL", "VERDE") and tarifa_cadastro.split("_")[-1].upper() != estrutura:
        obs.append(f"Estrutura tarifária do Relatório ({estrutura.title()}) difere do cadastro ({tarifa_cadastro})")
    mes_planilha, ano_planilha = ref_para_mes_ano_planilha(referencia)

    return {
        "arquivo": arquivo,
        "concessionaria": CONCESSIONARIA_ALUPAR,
        "fonte_energia": "Mercado Livre Incentivado",
        "tarifa_modalidade": tarifa_cadastro,
        "bandeira": "Vermelha2",
        "uc": uc,
        "uc_formatada": uc,
        "unidade": unidade,
        "referencia": referencia,
        "mes_planilha": mes_planilha,
        "ano_planilha": ano_planilha,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": nfe.get("endereco", ""),
        # Consumo e composição do valor ficam VAZIOS (None -> célula em branco na planilha):
        # só "valor_total" é preenchido. O kWh da unidade vem da fatura CEMIG correspondente.
        "kwh_medido": None,
        "kwh_cativo": None,
        "kwh_hp": None,
        "kwh_hfp": None,
        "valor_cativo": None,
        "kwh_injetado": None,
        "valor_injetado": None,
        "outros_valores": None,
        "saldo_geracao": None,
        "valor_total": round(valor_total, 2),
        "tem_injecao": False,
        "observacao": "; ".join(obs),
        # Campos extras do mercado livre (o app e a planilha atual ignoram; sem MWh de propósito)
        "contrato": fat.get("contrato", ""),
        "nota_fiscal": nfe.get("nota_fiscal", ""),
        "demanda_kw": rel.get("demanda_kw", 0.0),
        "estrutura_tarifaria": rel.get("estrutura_tarifaria", ""),
        "preco_mwh": nfe.get("preco_mwh", 0.0),
        "valor_sem_icms": nfe.get("valor_sem_icms") or fat.get("valor_sem_icms", 0.0),
        "icms_st": nfe.get("icms_st", 0.0),
        "economia": rel.get("economia", 0.0),
        "economia_pct": rel.get("economia_pct", 0.0),
    }


def processar_pdf_avulso(texto: str, nome_arquivo: str) -> Optional[Dict[str, Any]]:
    """PDF ALUPAR/ACE enviado solto (fora de uma pasta com os 4 arquivos).

    Só a Fatura gera registro (incompleto, sem NF e Relatório). Relatório e DANFE soltos são
    ignorados, para não duplicar a unidade quando o pacote completo também é enviado.
    """
    if classificar_documento(texto) != "fatura":
        return None
    return montar_registro_alupar(texto, "", None, "", nome_arquivo)
