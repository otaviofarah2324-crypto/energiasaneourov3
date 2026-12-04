"""Extração de faturas de energia (CEMIG Grupo B/A com HP e HFP, NETZ, COMERC, ACE/ALUPAR)."""

import hashlib
import io
import os
import posixpath
import re
import zipfile
from typing import Any, Callable, Dict, List, Optional

from pypdf import PdfReader

from .config import (
    CONCESSIONARIA_ALUPAR,
    CONCESSIONARIA_NETZ,
    MESES_NUM,
    MESES_PLANILHA,
    MESES_PT,
    UC_PARA_UNIDADE,
    UNIDADES_ALTA_TENSAO,
    normalizar_nome_unidade,
)


def parse_brl_number(val_str: Any) -> float:
    """Converte número no padrão brasileiro estrito:
    - '.' é SEMPRE divisor de milhar (removido; nunca usado como separador decimal).
    - ',' é SEMPRE separador decimal (convertido para '.').
    Exemplos: '1.234,56' -> 1234.56 | '2.943,00' -> 2943.0 | '2.943' -> 2943.0 | '7.085' -> 7085.0.
    """
    if val_str is None:
        return 0.0
    if isinstance(val_str, (int, float)) and not isinstance(val_str, bool):
        return float(val_str)
    s = re.sub(r"[^\d,.-]", "", str(val_str).strip())
    if not s or s in {"-", ".", ","}:
        return 0.0
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def normalizar_referencia(texto: str, nome_arquivo: str = "") -> str:
    """Normaliza referência de fatura para MMM/YYYY (ex: OUT/2026)."""
    for fonte in (texto, nome_arquivo):
        if not fonte:
            continue
        m = re.search(
            r"(?:Referente\s+a|M[êe]s\s+(?:de\s+)?Refer[êe]ncia|Ref\.?\s*:?)\s*"
            r"([A-Za-zÇç]{3,9})\s*[/\-]\s*(20\d{2}|\d{2})",
            fonte,
            re.IGNORECASE,
        )
        if not m:
            m = re.search(
                r"\b(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ|"
                r"Janeiro|Fevereiro|Mar[çc]o|Abril|Maio|Junho|Julho|Agosto|Setembro|Outubro|Novembro|Dezembro)"
                r"\s*[/\-]\s*(20\d{2}|\d{2})\b",
                fonte,
                re.IGNORECASE,
            )
        if m:
            mes_raw = m.group(1).upper()
            ano_raw = m.group(2)
            if len(ano_raw) == 2:
                ano_raw = "20" + ano_raw
            mes_num = MESES_NUM.get(mes_raw) or MESES_NUM.get(mes_raw[:3])
            if mes_num:
                return f"{MESES_PT[mes_num]}/{ano_raw}"
    return ""


def ref_para_mes_ano_planilha(ref_str: str) -> tuple[str, Optional[int]]:
    """Converte 'OUT/2026' -> ('Outubro', 2026) no padrão das colunas L:O de Controle_Energia."""
    if not ref_str or "/" not in ref_str:
        return "", None
    mes_txt, ano_txt = ref_str.split("/", 1)
    mes_num = MESES_NUM.get(mes_txt.strip().upper(), 0)
    if not mes_num:
        return "", None
    try:
        ano = int(ano_txt.strip())
    except ValueError:
        ano = None
    return MESES_PLANILHA[mes_num], ano


def ref_para_ordem_cronologica(ref_str: str) -> str:
    """Converte OUT/2026 -> 2026-10 para ordenação cronológica."""
    if not ref_str or "/" not in ref_str:
        return "9999-99"
    mes_txt, ano_txt = ref_str.split("/", 1)
    mes_num = MESES_NUM.get(mes_txt.strip().upper(), 99)
    return f"{ano_txt.strip()}-{mes_num:02d}"


_OCR_CACHE: Dict[str, str] = {}
_OCR_MAX_PAGINAS = 3


def _idioma_ocr(pytesseract) -> str:
    try:
        return "por" if "por" in pytesseract.get_languages(config="") else "eng"
    except Exception:
        return "eng"


def ocr_pdf(pdf_bytes: bytes, dpi: int = 300) -> str:
    """OCR de PDF sem camada de texto (ex.: faturas CEMIG Alta Tensão e NETZ impressas como imagem)."""
    chave = hashlib.sha1(pdf_bytes).hexdigest()
    if chave in _OCR_CACHE:
        return _OCR_CACHE[chave]
    try:
        import pypdfium2 as pdfium
        import pytesseract
    except ImportError:
        return ""
    try:
        lang = _idioma_ocr(pytesseract)
        pdf = pdfium.PdfDocument(pdf_bytes)
        partes = []
        for i in range(min(len(pdf), _OCR_MAX_PAGINAS)):
            img = pdf[i].render(scale=dpi / 72).to_pil().convert("L")
            partes.append(pytesseract.image_to_string(img, lang=lang, config="--psm 6"))
        texto = "\n".join(partes)
    except Exception:
        return ""
    _OCR_CACHE[chave] = texto
    return texto


def extrair_texto_pdf(pdf_bytes: bytes) -> str:
    """Extrai texto de todas as páginas de um PDF: pypdf, depois pdfplumber e, por último, OCR."""
    partes: List[str] = []
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        for page in reader.pages:
            t = page.extract_text() or ""
            if t.strip():
                partes.append(t)
    except Exception:
        pass

    texto = "\n".join(partes)
    if len(texto.strip()) < 40:
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                partes_pl = [(p.extract_text() or "") for p in pdf.pages]
            texto = "\n".join(partes_pl)
        except Exception:
            pass
    if len(texto.strip()) < 40:
        texto = ocr_pdf(pdf_bytes)
    return texto


def detectar_concessionaria(texto: str) -> str:
    from .alupar import classificar_documento
    from .netz import classificar_netz

    if classificar_documento(texto):
        return CONCESSIONARIA_ALUPAR
    if classificar_netz(texto):
        return CONCESSIONARIA_NETZ
    t = texto.upper()
    if "CEMIG" in t:
        return "CEMIG"
    if "NETZ" in t:
        return "NETZ"
    if "VAGALUME" in t or "COMERC" in t:
        return "COMERC"
    if "ALUPAR" in t or re.search(r"\bACE\b", t):
        return "ACE"
    return "CEMIG"


def inferir_nome_unidade(uc_numerica: str, nome_arquivo: str, texto: str) -> str:
    """Resolve o nome padronizado SNO_... pela UC ou fallback pelo nome do arquivo/texto."""
    if uc_numerica in UC_PARA_UNIDADE:
        return UC_PARA_UNIDADE[uc_numerica]

    base = os.path.splitext(os.path.basename(nome_arquivo))[0]
    base_sem_uc = re.sub(r"[_\-\s]*\d{6,14}$", "", base).strip(" _-")
    if base_sem_uc:
        resolvido = normalizar_nome_unidade(base_sem_uc)
        if resolvido:
            return resolvido
        if base_sem_uc.upper() not in {"FATURA", "CONTA", "CEMIG", "ENERGIA"}:
            return base_sem_uc if base_sem_uc.startswith("SNO_") else f"SNO_{base_sem_uc}"

    if texto:
        for termo in ("reservatorio dionisio", "reserv. dionisio", "caixa 600"):
            if termo in texto.lower():
                resolvido_txt = normalizar_nome_unidade(termo)
                if resolvido_txt:
                    return resolvido_txt

    return f"UC {uc_numerica}" if uc_numerica else base


def _detectar_bandeira(texto: str) -> Optional[str]:
    m = re.search(
        r"Bandeira\s+(Verde|Amarela|Vermelha\s*(?:Patamar\s*)?[12I]{1,2})",
        texto,
        re.IGNORECASE,
    )
    if not m:
        return None
    b = m.group(1).strip().lower()
    if "verde" in b:
        return "Verde"
    if "amarela" in b:
        return "Amarela"
    if "2" in b or "ii" in b:
        return "Vermelha2"
    if "1" in b or "i" in b:
        return "Vermelha1"
    return "Vermelha2"


def _detectar_alta_tensao_e_modalidade(texto: str, unidade: str) -> tuple[bool, str]:
    """Identifica se a fatura CEMIG é Grupo A (Alta Tensão) e se a modalidade é Verde ou Azul."""
    t = texto.upper()
    eh_grupo_a = bool(
        unidade in UNIDADES_ALTA_TENSAO
        or re.search(r"\bGRUPO\s*A\b|\bA4\b|\bA3A?\b|HORO[\s\-]*SAZONAL|DEMANDA\s+(?:ATIVA|CONTRATADA|ULTRAPASSAGEM)", t)
        or (re.search(r"\bPONTA\b", t) and re.search(r"FORA\s+(?:DE\s+)?PONTA|\bHFP\b", t))
    )
    if not eh_grupo_a:
        return False, "Baixa Tensão_Convencional"

    if re.search(r"\bAZUL\b|HOR[ÁA]RIA\s+AZUL|DEMANDA\s+(?:ATIVA\s+)?PONTA", t):
        return True, "Alta Tensão_Azul"
    if re.search(r"\bVERDE\b|HOR[ÁA]RIA\s+VERDE", t):
        return True, "Alta Tensão_Verde"

    if unidade in UNIDADES_ALTA_TENSAO:
        return True, UNIDADES_ALTA_TENSAO[unidade]["cemig_tarifa"]
    return True, "Alta Tensão_Verde"


def _extrair_consumo_hp_hfp_cemig(texto: str) -> tuple[float, float]:
    """Extrai Consumo Ponta (HP -> col AC) e Fora de Ponta (HFP -> col AD) em faturas CEMIG Grupo A."""
    kwh_hp = 0.0
    kwh_hfp = 0.0

    # 1. Linhas da tabela "Itens da Fatura" (Consumo Ativo Ponta/FP, Energia Elétrica Ponta/FP, Uso Sist. Distr. Ponta/FP)
    padroes_hp = [
        # Layout atual da CEMIG (TUSD Livre A4 Verde): "Componente Encargo HP kWh 7.085 ..."
        r"Componente\s+Encargo\s+HP\b[^\n|]*?(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)",
        r"(?:Consumo\s+(?:Ativo\s+)?|Energia\s+(?:El[ée]trica|Ativa)\s+|Uso\s+Sist\.?\s*Distr\.?\s+)Ponta\b[^\n|]*?(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)",
        r"(?:Consumo|Energia)\s+HP\b[^\n|]*?(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)",
    ]
    padroes_hfp = [
        r"Componente\s+Encargo\s+HFP\b[^\n|]*?(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)",
        r"(?:Consumo\s+(?:Ativo\s+)?|Energia\s+(?:El[ée]trica|Ativa)\s+|Uso\s+Sist\.?\s*Distr\.?\s+)Fora\s+(?:de\s+)?Ponta\b[^\n|]*?(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)",
        r"(?:Consumo|Energia)\s+(?:FP|HFP)\b[^\n|]*?(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)",
    ]

    for pat in padroes_hp:
        achados = [parse_brl_number(m.group(1)) for m in re.finditer(pat, texto, re.IGNORECASE)]
        achados = [v for v in achados if v > 0]
        if achados:
            # Evita somar duas vezes quando TUSD e TE aparecem em linhas separadas com o mesmo kWh
            kwh_hp = max(achados)
            break

    for pat in padroes_hfp:
        achados = [parse_brl_number(m.group(1)) for m in re.finditer(pat, texto, re.IGNORECASE)]
        achados = [v for v in achados if v > 0]
        if achados:
            kwh_hfp = max(achados)
            break

    # 2. Fallback: tabela "Informações Técnicas" / Leitura dos Medidores (Ponta e Fora Ponta)
    if kwh_hp == 0.0:
        for m in re.finditer(
            r"(?:Energia\s+Ativa|Consumo)\s+Ponta\b[^\n]*?\b([\d.,]+)\s*$",
            texto,
            re.IGNORECASE | re.MULTILINE,
        ):
            v = parse_brl_number(m.group(1))
            if v > 0:
                kwh_hp += v

    if kwh_hfp == 0.0:
        for m in re.finditer(
            r"(?:Energia\s+Ativa|Consumo)\s+Fora\s+(?:de\s+)?Ponta\b[^\n]*?\b([\d.,]+)\s*$",
            texto,
            re.IGNORECASE | re.MULTILINE,
        ):
            v = parse_brl_number(m.group(1))
            if v > 0:
                kwh_hfp += v

    return round(kwh_hp, 2), round(kwh_hfp, 2)


def parse_fatura_cemig(texto: str, nome_arquivo: str = "") -> Dict[str, Any]:
    """Parser CEMIG Grupo B (Convencional B3 -> col AB) e Grupo A (Alta Tensão HP/HFP -> cols AC e AD)."""
    uc_match = re.search(
        r"(?:N\.?[º°o]\s*DA\s*UNIDADE\s*CONSUMIDORA|UNIDADE\s+CONSUMIDORA)\s*[:\-]?\s*"
        r"(\d{1,2}\.\d{3}\.\d{3}\.\d{3}-\d{2}|\d{10,13})",
        texto,
        re.IGNORECASE,
    )
    if not uc_match:
        uc_match = re.search(r"\b(\d{1,2}\.\d{3}\.\d{3}\.\d{3}-\d{2})\b", texto)

    uc_formatada = uc_match.group(1) if uc_match else ""
    uc_numerica = re.sub(r"\D", "", uc_formatada)
    if not uc_numerica:
        m_fn = re.search(r"(\d{10,13})", nome_arquivo)
        if m_fn:
            uc_numerica = m_fn.group(1)
            uc_formatada = uc_numerica

    unidade = inferir_nome_unidade(uc_numerica, nome_arquivo, texto)
    referencia = normalizar_referencia(texto, nome_arquivo)
    mes_planilha, ano_planilha = ref_para_mes_ano_planilha(referencia)

    venc_match = re.search(r"Vencimento\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", texto, re.IGNORECASE)
    vencimento = venc_match.group(1) if venc_match else ""

    end_match = re.search(
        r"((?:RUA|AV|AVENIDA|RODOVIA|ALM|ALAMEDA|PRACA|PRAÇA|TRAVESSA|ESTRADA|VIA|FAZENDA|SITIO|CHACARA)\b"
        r"[^\n]+(?:\n[^\n]+){0,2}?\n\d{5}-\d{3}\s+[A-ZÀ-Ú\s]+,\s*MG)",
        texto,
        re.IGNORECASE,
    )
    endereco = re.sub(r"\s*\n\s*", " - ", end_match.group(1).strip()) if end_match else ""

    tot_match = re.search(
        r"(?:Valor\s+a\s+pagar\s*\(R\$\)|Total\s+a\s+pagar\s*R\$)\s*([\d.,]+)",
        texto,
        re.IGNORECASE,
    )
    if not tot_match:
        tot_match = re.search(r"\bTOTAL\b[^\d\n]*([\d.,]+)", texto, re.IGNORECASE)
    valor_total = parse_brl_number(tot_match.group(1)) if tot_match else 0.0

    eh_alta_tensao, tarifa_modalidade = _detectar_alta_tensao_e_modalidade(texto, unidade)
    bandeira = _detectar_bandeira(texto)

    kwh_cativo: Optional[float] = None
    kwh_hp: Optional[float] = None
    kwh_hfp: Optional[float] = None
    valor_cativo = 0.0
    kwh_injetado = 0.0
    valor_injetado = 0.0
    outros_valores = 0.0

    tem_injecao = bool(
        re.search(
            r"SALDO\s+ATUAL\s+DE\s+GERA[ÇC][ÃA]O|Energia\s+SCEE|Energia\s+compensada|Energia\s+Injetada",
            texto,
            re.IGNORECASE,
        )
    )

    if eh_alta_tensao:
        hp_val, hfp_val = _extrair_consumo_hp_hfp_cemig(texto)
        kwh_hp = hp_val if hp_val > 0 else None
        kwh_hfp = hfp_val if hfp_val > 0 else None
        kwh_cativo = None
    else:
        cat_acc = 0.0
        for m in re.finditer(
            r"Energia\s+El[ée]trica(?:\s+[ÚU]nico)?\s*(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
            texto,
            re.IGNORECASE,
        ):
            cat_acc += parse_brl_number(m.group(1))
            valor_cativo += parse_brl_number(m.group(3))

        for m in re.finditer(
            r"Custo\s+de\s+Disponibilidade\s*(?:\|\s*)*([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
            texto,
            re.IGNORECASE,
        ):
            valor_cativo += parse_brl_number(m.group(2))

        kwh_cativo = round(cat_acc, 2)

    for m in re.finditer(
        r"Energia\s+SCEE[^\n|]*\s*(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        kwh_injetado += parse_brl_number(m.group(1))
        valor_injetado += parse_brl_number(m.group(3))

    for m in re.finditer(
        r"Energia\s+compensada\s+GD[^\n|]*\s*(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        valor_injetado += parse_brl_number(m.group(3))

    for m in re.finditer(
        r"(?:Contrib\s+Ilum\s+Publica|Compensa[çc][ãa]o\s+DIC)[^\n|\d]*(?:\|\s*)*(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        outros_valores += parse_brl_number(m.group(1))

    kwh_medido = 0.0
    for m in re.finditer(
        r"Energia\s+kWh\s*\|\s*[^\s|]+\s*\|\s*[\d.,]+\s*\|\s*[\d.,]+\s*\|\s*[\d.,]+\s*\|\s*([\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        kwh_medido += parse_brl_number(m.group(1))

    if kwh_medido == 0.0 and eh_alta_tensao:
        kwh_medido = (kwh_hp or 0.0) + (kwh_hfp or 0.0)

    saldo_match = re.search(
        r"SALDO\s+ATUAL\s+DE\s+GERA[ÇC][ÃA]O\s*:\s*([\d.,]+)\s*kWh",
        texto,
        re.IGNORECASE,
    )
    saldo_geracao = parse_brl_number(saldo_match.group(1)) if saldo_match else 0.0

    observacoes: List[str] = []
    if eh_alta_tensao and (kwh_hp is None or kwh_hfp is None):
        observacoes.append("Alta Tensão CEMIG: conferir leitura de Consumo HP / HFP")

    fonte_energia = "Mercado Livre Incentivado" if eh_alta_tensao else "Mercado Cativo (GRID)"

    return {
        "arquivo": nome_arquivo,
        "concessionaria": "CEMIG",
        "fonte_energia": fonte_energia,
        "tarifa_modalidade": tarifa_modalidade,
        "bandeira": bandeira or ("Vermelha2" if not eh_alta_tensao else None),
        "uc": uc_numerica,
        "uc_formatada": uc_formatada,
        "unidade": unidade,
        "referencia": referencia,
        "mes_planilha": mes_planilha,
        "ano_planilha": ano_planilha,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": endereco,
        "kwh_cativo": kwh_cativo,
        "kwh_hp": kwh_hp,
        "kwh_hfp": kwh_hfp,
        "valor_cativo": round(valor_cativo, 2) if not eh_alta_tensao else None,
        "kwh_injetado": round(kwh_injetado, 2) if kwh_injetado else None,
        "valor_injetado": round(valor_injetado, 2) if valor_injetado else None,
        "outros_valores": round(outros_valores, 2) if outros_valores else None,
        "valor_total": round(valor_total, 2),
        "kwh_medido": round(kwh_medido, 2) if kwh_medido else None,
        "saldo_geracao": round(saldo_geracao, 2) if saldo_geracao else None,
        "tem_injecao": tem_injecao,
        "observacao": "; ".join(observacoes),
    }


def processar_pdf_bytes(pdf_bytes: bytes, nome_arquivo: str = "") -> List[Dict[str, Any]]:
    """Extrai texto/OCR de um PDF avulso e encaminha ao parser da concessionária correspondente.

    ALUPAR/ACE: só a Fatura gera registro (incompleto, sem Relatório e NF). Relatório e DANFE soltos
    são ignorados; o pacote completo (pasta com Fatura + Relatório + NF.xml) é tratado em _processar_zip.
    """
    from .alupar import processar_pdf_avulso
    from .netz import parse_fatura_netz

    texto = extrair_texto_pdf(pdf_bytes)
    conc = detectar_concessionaria(texto)

    if conc == CONCESSIONARIA_ALUPAR:
        reg = processar_pdf_avulso(texto, nome_arquivo)
        return [finalizar_extracao_registro(reg)] if reg else []
    if conc in (CONCESSIONARIA_NETZ, "COMERC"):
        return [finalizar_extracao_registro(parse_fatura_netz(texto, nome_arquivo))]

    reg = parse_fatura_cemig(texto, nome_arquivo)
    return [finalizar_extracao_registro(reg)]


def _nome_entrada_zip(info: zipfile.ZipInfo) -> str:
    """Caminho da entrada do ZIP com acentos corrigidos e separador '/'."""
    nome = info.filename
    if not info.flag_bits & 0x800:  # UTF-8 não declarado: o Python decodificou como cp437
        try:
            nome = nome.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    # algumas ferramentas gravam os acentos como "#U00e7"
    nome = re.sub(r"#U([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), nome)
    return nome.replace("\\", "/")


def _processar_zip(raw: bytes, progresso: Optional[Callable[[str], None]] = None) -> List[Dict[str, Any]]:
    """Processa um ZIP: pastas ALUPAR/ACE (Fatura + Relatório + NF.xml -> 1 registro) e PDFs soltos."""
    from .alupar import classificar_documento, montar_registro_alupar, papel_do_arquivo  # evita import circular

    def avisar(msg: str) -> None:
        if progresso:
            progresso(msg)

    registros: List[Dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        entradas: Dict[str, zipfile.ZipInfo] = {}
        for info in zf.infolist():
            caminho = _nome_entrada_zip(info)
            base = posixpath.basename(caminho)
            if info.is_dir() or caminho.startswith("__MACOSX/") or not base or base.startswith((".", "__")):
                continue
            entradas[caminho] = info

        # 1) Pacotes ALUPAR/ACE: uma pasta por unidade, com Fatura.pdf, Relatorio.pdf, DANFE.pdf e NF.xml
        pastas: Dict[str, Dict[str, str]] = {}
        for caminho in sorted(entradas):
            papel = papel_do_arquivo(posixpath.basename(caminho))
            if papel:
                pastas.setdefault(posixpath.dirname(caminho), {}).setdefault(papel, caminho)

        consumidos = set()
        for pasta, arqs in pastas.items():
            textos = {
                papel: extrair_texto_pdf(zf.read(entradas[arqs[papel]]))
                for papel in ("fatura", "relatorio")
                if papel in arqs
            }
            eh_alupar = (
                classificar_documento(textos.get("fatura", "")) == "fatura"
                or classificar_documento(textos.get("relatorio", "")) == "relatorio"
            )
            if not eh_alupar:
                continue  # pasta de outra origem (ex.: CEMIG com arquivo chamado "Fatura..."): segue o fluxo normal
            xml_bytes = zf.read(entradas[arqs["xml"]]) if "xml" in arqs else None
            avisar(f"ALUPAR/ACE — pasta {posixpath.basename(pasta) or '(raiz)'}")
            registros.append(
                finalizar_extracao_registro(
                    montar_registro_alupar(
                        textos.get("fatura", ""),
                        textos.get("relatorio", ""),
                        xml_bytes,
                        posixpath.basename(pasta),
                        arqs.get("fatura") or arqs["relatorio"],
                    )
                )
            )
            consumidos.update(arqs.values())

        # 2) Demais PDFs (CEMIG, NETZ...)
        for caminho in sorted(entradas):
            if caminho in consumidos or not caminho.lower().endswith(".pdf"):
                continue
            avisar(posixpath.basename(caminho))
            registros.extend(processar_pdf_bytes(zf.read(entradas[caminho]), posixpath.basename(caminho)))
    return registros


def processar_arquivos_upload(
    arquivos: List[tuple[str, bytes]],
    progresso: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, Any]]:
    """Processa uploads (PDFs avulsos ou ZIPs) e devolve os registros por mês e unidade (ordem alfabética).

    progresso: função opcional chamada com uma mensagem a cada pacote/arquivo lido (alimenta a tela).
    """
    resultados: List[Dict[str, Any]] = []
    hashes_vistos: set[str] = set()
    for nome, conteudo in arquivos:
        file_hash = calcular_hash_bytes(conteudo)
        if file_hash in hashes_vistos:
            if progresso:
                progresso(f"Ignorando arquivo duplicado (SHA-256): {os.path.basename(nome)}")
            continue
        hashes_vistos.add(file_hash)

        lower = nome.lower()
        if lower.endswith(".zip"):
            if progresso:
                progresso(f"Abrindo {nome}")
            resultados.extend(_processar_zip(conteudo, progresso))
        elif lower.endswith(".pdf"):
            if progresso:
                progresso(os.path.basename(nome))
            resultados.extend(processar_pdf_bytes(conteudo, os.path.basename(nome)))

    resultados.sort(key=lambda r: (r.get("ordem_mes", "9999-99"), str(r.get("unidade", "")).upper(), r.get("concessionaria", "")))
    return resultados


FORNECEDORES_AUXILIARES = {"ACE", "ALUPAR", "COMERC", "NETZ"}


def calcular_hash_bytes(conteudo: bytes) -> str:
    """Gera hash SHA-256 para descartar arquivos idênticos no mesmo lote de upload."""
    return hashlib.sha256(conteudo).hexdigest()


def normalizar_registro_cemig(registro: Dict[str, Any]) -> Dict[str, Any]:
    """Garante que faturas CEMIG nunca gravem valor na coluna de consumo injetado,
    preservando apenas a flag booleana (tem_injecao / tem_injetada) que cria a guia auxiliar abaixo.
    """
    conc = str(registro.get("concessionaria") or registro.get("fornecedor") or "").strip().upper()
    if conc != "CEMIG":
        return registro

    val_inj_kwh = registro.get("kwh_injetado")
    val_inj_alt = registro.get("consumo_injetado")
    tem_gd = bool(
        registro.get("tem_injecao")
        or registro.get("tem_injetada")
        or (isinstance(val_inj_kwh, (int, float)) and val_inj_kwh > 0)
        or (isinstance(val_inj_alt, (int, float)) and val_inj_alt > 0)
    )

    registro["tem_injecao"] = tem_gd
    registro["tem_injetada"] = tem_gd
    # Nunca preenche a coluna de consumo injetado na linha da CEMIG
    registro["kwh_injetado"] = None
    if "consumo_injetado" in registro:
        registro["consumo_injetado"] = None
    return registro


def auditar_registro_extraido(
    registro: Dict[str, Any],
    historico_uc: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Valida padrão de UC, tarifa implícita (R$/kWh) e desvio frente ao histórico da UC."""
    from statistics import mean

    alertas: List[str] = list(registro.get("alertas") or [])
    conc = str(registro.get("concessionaria") or registro.get("fornecedor") or "").strip().upper()
    uc_limpa = re.sub(r"\D", "", str(registro.get("uc") or ""))

    if uc_limpa and len(uc_limpa) not in range(10, 14):
        msg_uc = f"UC fora do padrão de 10 a 13 dígitos ({uc_limpa})"
        if msg_uc not in alertas:
            alertas.append(msg_uc)

    # Consumo total medido conforme tipo de fatura
    consumo = registro.get("consumo_kwh")
    if consumo is None:
        if conc == "CEMIG":
            if registro.get("kwh_cativo") is not None:
                consumo = registro.get("kwh_cativo")
            else:
                hp = registro.get("kwh_hp") or 0.0
                hfp = registro.get("kwh_hfp") or 0.0
                consumo = (hp + hfp) if (hp or hfp) else None
        elif conc in {"NETZ", "COMERC"}:
            consumo = registro.get("kwh_injetado")

    valor = registro.get("valor_total")

    # Checagem de tarifa efetiva (não se aplica a ACE/ALUPAR que levam apenas valor total)
    if (
        conc not in {"ACE", "ALUPAR", "ALUPAR / ACE"}
        and isinstance(consumo, (int, float))
        and consumo > 100
        and isinstance(valor, (int, float))
        and valor > 0
    ):
        tarifa_efetiva = valor / consumo
        if tarifa_efetiva < 0.25 or tarifa_efetiva > 2.50:
            msg_tar = (
                f"Tarifa implícita atípica: R$ {tarifa_efetiva:.2f}/kWh "
                f"(verificar separador decimal/OCR)"
            )
            if msg_tar not in alertas:
                alertas.append(msg_tar)

    # Comparação com média histórica da mesma unidade/UC na planilha
    if historico_uc and isinstance(valor, (int, float)) and valor > 0:
        valores_hist = [
            float(h["valor_total"])
            for h in historico_uc
            if isinstance(h.get("valor_total"), (int, float)) and h["valor_total"] > 0
        ]
        if len(valores_hist) >= 2:
            media_hist = mean(valores_hist[-6:])
            variacao = abs(valor - media_hist) / media_hist
            if variacao > 0.40:
                msg_hist = (
                    f"Valor R$ {valor:.2f} difere {variacao:.0%} da média histórica "
                    f"(R$ {media_hist:.2f})"
                )
                if msg_hist not in alertas:
                    alertas.append(msg_hist)

    registro["alertas"] = alertas
    registro["precisa_revisao"] = bool(alertas)

    if alertas:
        obs_atual = str(registro.get("observacao") or "").strip()
        novos = [f"[ALERTA] {a}" for a in alertas if f"[ALERTA] {a}" not in obs_atual]
        if novos:
            prefixo = f"{obs_atual}; " if obs_atual else ""
            registro["observacao"] = prefixo + "; ".join(novos)

    return registro


def finalizar_extracao_registro(
    registro: Dict[str, Any],
    historico_uc: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Pipeline único chamado ao final da extração de qualquer fatura."""
    registro = normalizar_registro_cemig(registro)
    registro = auditar_registro_extraido(registro, historico_uc=historico_uc)
    return registro
