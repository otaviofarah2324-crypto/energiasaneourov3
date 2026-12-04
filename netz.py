"""Parser das faturas NETZ (energia injetada / geração distribuída por assinatura).

A fatura NETZ tem uma página com:
  - cabeçalho: MÊS DE REFERÊNCIA (OUT/26), VENCIMENTO, VALOR A PAGAR;
  - Nº INSTALAÇÃO CEMIG (a UC, ex.: 12.052.495.018-24) e Nº DA FATURA;
  - itens: ENERGIA INJETADA NETZ (kWh x tarifa), DESCONTO PLANO CLIENTE NETZ (%) e, às vezes,
    SALDOS ANTERIORES; depois TOTAL CLIENTE NETZ;
  - rodapé repetindo referência, vencimento e valor, mais a linha digitável do boleto (os últimos
    dígitos dela são o valor em centavos).

Há dois tipos de PDF: com texto (gerados pela NETZ) e sem texto (impressos como imagem). Os sem texto
passam por OCR (rg.extract.ocr_pdf); como o OCR pode errar dígitos, cada campo é lido em mais de um
lugar da fatura e conferido (UC x nome do arquivo, kWh x tarifa = valor, itens = total, valor x boleto).
Divergências não bloqueiam a leitura: vão para o campo "observacao".

Como a planilha de controle lança a NETZ: os kWh da ENERGIA INJETADA vão em "Energia Injetada / GD (kWh)"
e o VALOR A PAGAR em "Valor Total Fatura (R$)". Consumo medido, cativo e demais valores ficam em branco.
"""

import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from .config import CONCESSIONARIA_NETZ, MESES_NUM, MESES_PT
from .extract import inferir_nome_unidade, parse_brl_number, ref_para_ordem_cronologica

_NUM = r"\d{1,3}(?:\.\d{3})*,\d{2}"          # 1.234,56
_UC_PONTUADA = re.compile(r"(?<![\d.])(\d{1,2}\.\d{3}\.\d{3}\.\d{3}-\d{2})(?![\d-])")
_MES_REF = re.compile(r"\b(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)\s*/\s*(\d{2}|20\d{2})\b")  # só maiúsculas: o gráfico usa "Out/26"
_DATA = re.compile(r"\b(\d{2}/\d{2}/20\d{2})\b")


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))


def classificar_netz(texto: str) -> bool:
    """True se o texto é de uma fatura NETZ (o OCR perde acentos, por isso a comparação é sem acento)."""
    if not texto:
        return False
    t = _sem_acento(texto).upper()
    return "NETZ" in t and bool(re.search(r"ENERGIA\s+INJETADA\s+NETZ|TOTAL\s+CLIENTE\s+NETZ|NETZENERGIA", t))


def _mais_comum(itens: List[Any]) -> Any:
    return Counter(itens).most_common(1)[0][0] if itens else None


def _numeros(linha: str) -> List[str]:
    return re.findall(r"\d[\d.]*,\d+", linha)


def _valor_da_linha(linha: str) -> Tuple[float, bool]:
    """(valor, negativo) do último valor em R$ da linha ('- R$ 3.269,13' -> (3269.13, True))."""
    achados = list(re.finditer(rf"([-–—]\s*)?R?\S{{0,2}}\s*({_NUM})\s*$", linha.strip()))
    if not achados:
        return 0.0, False
    m = achados[-1]
    return parse_brl_number(m.group(2)), bool(m.group(1))


def _itens_da_fatura(t: str) -> List[Dict[str, Any]]:
    """Linhas entre o cabeçalho dos itens e 'TOTAL CLIENTE NETZ'."""
    m = re.search(r"ITENS\s+DA\s+FATURA.*?VALOR[^\n]*\n(.*?)TOTAL\s+CLIENTE\s+NETZ", t, re.S | re.I)
    linhas = m.group(1).splitlines() if m else [
        l for l in t.splitlines() if re.search(r"ENERGIA\s+INJETADA\s+NETZ|DESCONTO\s+PLANO|SALDOS?\s+ANTERIORES?", l, re.I)
    ]
    itens = []
    for linha in linhas:
        linha = linha.strip()
        if not linha or not _numeros(linha):
            continue
        desc = re.split(r"\s(?:kWh|R\S{0,2}\s*\d|\d)", linha, maxsplit=1)[0].strip().upper()
        valor, negativo = _valor_da_linha(linha)
        itens.append({"descricao": desc, "linha": linha, "valor": valor, "negativo": negativo})
    return itens


def _valores_a_pagar(t: str) -> List[float]:
    """Valor da fatura lido em cada lugar onde aparece (cabeçalho, 'TOTAL CLIENTE NETZ', rodapé, boleto)."""
    achados = []
    for m in re.finditer(r"VALOR\s+A\s+PAGAR", t, re.I):
        n = re.search(rf"R\S{{0,2}}\s*({_NUM})", t[m.end(): m.end() + 200])
        if n:
            achados.append(parse_brl_number(n.group(1)))
    m = re.search(rf"TOTAL\s+CLIENTE\s+NETZ[^\d\n]*({_NUM})", t, re.I)
    if m:
        achados.append(parse_brl_number(m.group(1)))
    # Linha digitável: ... <dígito verificador> <fator de vencimento (4)><valor em centavos (10)>
    m = re.search(r"\b0?3399[.\d ]+?\s(\d{13,14})\s*$", t, re.M)
    if m:
        achados.append(round(int(m.group(1)[4:]) / 100, 2))
    return [v for v in achados if v]


def parse_fatura_netz(texto: str, nome_arquivo: str = "", lido_por_ocr: Optional[bool] = None) -> Dict[str, Any]:
    t = _sem_acento(texto)
    obs: List[str] = []

    # --- UC (Nº INSTALAÇÃO CEMIG) ---
    ucs = [re.sub(r"\D", "", u) for u in _UC_PONTUADA.findall(t)]
    m_fn = re.search(r"(\d{11,13})(?=\.[A-Za-z]+$|$)", re.sub(r"\.[A-Za-z]+$", "", nome_arquivo or "") + ".x")
    uc_arquivo = m_fn.group(1) if m_fn else ""
    uc = uc_arquivo if uc_arquivo in ucs else (_mais_comum(ucs) or "")
    if len(set(ucs)) > 1 and uc_arquivo not in ucs:
        obs.append("UC lida diverge dentro da fatura (" + " / ".join(sorted(set(ucs))) + "): conferir")
    if uc and uc_arquivo and uc != uc_arquivo:
        obs.append(f"UC do arquivo ({uc_arquivo}) difere da UC interna do PDF ({uc})")
    if not uc and uc_arquivo:
        uc = uc_arquivo
        obs.append("UC não encontrada no PDF: usada a do nome do arquivo")
    uc_formatada = _formatar_uc(uc)

    # --- referência e vencimento ---
    ref_raw = _mais_comum(_MES_REF.findall(t))
    referencia = ""
    if ref_raw:
        mes, ano = MESES_NUM[ref_raw[0]], int(ref_raw[1])
        referencia = f"{MESES_PT[mes]}/{ano + 2000 if ano < 100 else ano}"
    else:
        obs.append("Mês de referência não identificado")
    vencimento = _mais_comum(_DATA.findall(t)) or ""

    # --- itens ---
    energia = {"kwh": None, "tarifa": 0.0, "valor": 0.0}
    desconto = {"pct": None, "valor": None}
    outros = 0.0
    saldos_anteriores = 0.0
    itens = _itens_da_fatura(t)
    for it in itens:
        d, linha = it["descricao"], it["linha"]
        if "ENERGIA" in d and "INJETADA" in d:
            nums = _numeros(linha)
            if len(nums) >= 3:
                energia = {"kwh": parse_brl_number(nums[0]), "tarifa": parse_brl_number(nums[1]), "valor": parse_brl_number(nums[-1])}
            else:
                obs.append("Linha de energia injetada incompleta: conferir kWh")
        elif "DESCONTO" in d:
            p = re.search(r"(\d+)\s*%", linha)
            desconto = {"pct": float(p.group(1)) if p else None, "valor": it["valor"]}
        else:
            sinal = -1 if it["negativo"] else 1
            outros += sinal * it["valor"]
            if "SALDO" in d:
                saldos_anteriores += sinal * it["valor"]
    kwh = energia["kwh"]
    if kwh is None:
        obs.append("Energia injetada (kWh) não identificada")

    # --- valor total: lido em vários pontos; vale o que fecha com os itens, senão o mais frequente ---
    candidatos = _valores_a_pagar(t)
    valor_total = 0.0
    if candidatos:
        fecha = [v for v in candidatos if energia["valor"] and abs(
            energia["valor"] - (desconto["valor"] or 0.0) + outros - v) <= 0.02]
        valor_total = _mais_comum(fecha) if fecha and desconto["valor"] is not None else _mais_comum(candidatos)
        if len(set(candidatos)) > 1:
            obs.append("Valor a pagar diverge entre os campos da fatura (" + " / ".join(
                f"{v:.2f}" for v in sorted(set(candidatos))) + f"): usado R$ {valor_total:.2f}, conferir")
    else:
        obs.append("Valor total não identificado")

    # --- conferências aritméticas ---
    if kwh and energia["tarifa"] and energia["valor"]:
        tol = 0.02 + kwh * 0.00001  # a tarifa vem arredondada em 5 casas
        if abs(kwh * energia["tarifa"] - energia["valor"]) > tol:
            obs.append("kWh x tarifa não fecha com o valor da energia injetada: conferir kWh")
    desconto_derivado = False
    if energia["valor"] and valor_total:
        if desconto["valor"] is None:  # linha do desconto (faixa colorida) nem sempre sai no OCR: vem do total
            desconto = {"pct": None, "valor": round(energia["valor"] + outros - valor_total, 2)}
            desconto_derivado = True
            if not 0 <= desconto["valor"] <= energia["valor"] * 0.6:
                obs.append(f"Desconto calculado fora do esperado (R$ {desconto['valor']:.2f}): conferir")
        elif abs(energia["valor"] - desconto["valor"] + outros - valor_total) > 0.02:
            obs.append("Itens da fatura não fecham com o valor a pagar: conferir")
    if desconto["pct"] is None and desconto["valor"] and energia["valor"]:
        desconto["pct"] = round(100 * desconto["valor"] / energia["valor"], 1)
    if saldos_anteriores:
        obs.append(f"Inclui Saldos Anteriores de R$ {saldos_anteriores:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))

    # --- endereço e nº da fatura ---
    m = re.search(r"Endere[çc]o\s*:\s*(.+)", texto or "", re.I)
    endereco = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
    fatura_netz = _mais_comum(re.findall(r"(?<!\d)(80\d{6})(?!\d)", t)) or ""

    unidade = inferir_nome_unidade(uc, nome_arquivo, texto)
    return {
        "arquivo": nome_arquivo,
        "concessionaria": CONCESSIONARIA_NETZ,
        "uc": uc,
        "uc_formatada": uc_formatada,
        "unidade": unidade,
        "referencia": referencia,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": endereco,
        # Como na planilha de controle: kWh da energia injetada + valor total. O resto fica em branco.
        "kwh_medido": None,
        "kwh_cativo": None,
        "valor_cativo": None,
        "kwh_injetado": kwh,
        "valor_injetado": None,
        "outros_valores": None,
        "valor_total": round(valor_total, 2) if valor_total else None,
        "saldo_geracao": None,
        "tem_injecao": True,
        "observacao": "; ".join(obs),
        # Campos extras (o app e a planilha atual ignoram)
        "fatura_netz": fatura_netz,
        "tarifa_kwh": energia["tarifa"],
        "valor_energia": energia["valor"],
        "desconto_pct": desconto["pct"],
        "valor_desconto": desconto["valor"],
        "desconto_calculado": desconto_derivado,
        "saldos_anteriores": saldos_anteriores,
    }


def _formatar_uc(uc: str) -> str:
    """'1205249501824' -> '12.052.495.018-24' (formato impresso na fatura)."""
    if len(uc) in (12, 13):
        return f"{uc[:-11]}.{uc[-11:-8]}.{uc[-8:-5]}.{uc[-5:-2]}-{uc[-2:]}"
    return uc
