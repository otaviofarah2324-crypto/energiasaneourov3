"""Extração de faturas de energia (CEMIG Grupo B/A, NETZ, COMERC/Vagalume, ACE, ALUPAR)."""

import hashlib
import io
import os
import posixpath
import re
import zipfile
from typing import Any, Dict, List, Optional

from pypdf import PdfReader

from .config import CONCESSIONARIA_ALUPAR, CONCESSIONARIA_NETZ, MESES_NUM, MESES_PT, UC_PARA_UNIDADE


def parse_brl_number(val_str: str) -> float:
    """Converte números em formato BR (1.234,56) ou misto/US (597.05) para float."""
    if not val_str:
        return 0.0
    s = re.sub(r"[^\d,.-]", "", str(val_str).strip())
    if not s or s in {"-", ".", ","}:
        return 0.0
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def normalizar_referencia(texto: str) -> str:
    """Normaliza referência de fatura para MMM/YYYY (ex: NOV/2026) e retorna chave ordenável YYYY-MM."""
    m = re.search(
        r"(?:Referente\s+a|M[êe]s\s+de\s+Refer[êe]ncia|Ref\.?\s*:?)\s*"
        r"([A-Za-zÇç]{3,9})\s*/\s*(20\d{2}|\d{2})",
        texto,
        re.IGNORECASE,
    )
    if not m:
        m = re.search(
            r"\b(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ|"
            r"Janeiro|Fevereiro|Mar[çc]o|Abril|Maio|Junho|Julho|Agosto|Setembro|Outubro|Novembro|Dezembro)"
            r"\s*/\s*(20\d{2})\b",
            texto,
            re.IGNORECASE,
        )
    if not m:
        return ""
    mes_raw = m.group(1).upper()
    ano_raw = m.group(2)
    if len(ano_raw) == 2:
        ano_raw = "20" + ano_raw
    mes_num = MESES_NUM.get(mes_raw) or MESES_NUM.get(mes_raw[:3])
    if not mes_num:
        return ""
    return f"{MESES_PT[mes_num]}/{ano_raw}"


def ref_para_ordem_cronologica(ref_str: str) -> str:
    """Converte NOV/2026 -> 2026-11 para ordenação cronológica."""
    if not ref_str or "/" not in ref_str:
        return "9999-99"
    mes_txt, ano_txt = ref_str.split("/", 1)
    mes_num = MESES_NUM.get(mes_txt.strip().upper(), 99)
    return f"{ano_txt.strip()}-{mes_num:02d}"


_OCR_CACHE: Dict[str, str] = {}   # o Streamlit reexecuta o script a cada clique: evita refazer o OCR
_OCR_MAX_PAGINAS = 3


def _idioma_ocr(pytesseract) -> str:
    try:
        return "por" if "por" in pytesseract.get_languages(config="") else "eng"
    except Exception:
        return "eng"


def ocr_pdf(pdf_bytes: bytes, dpi: int = 300) -> str:
    """OCR de PDF sem camada de texto (ex.: 'Microsoft Print to PDF', faturas NETZ impressas em PDF).

    Precisa de pypdfium2 + pytesseract + o programa Tesseract instalado. Se algo faltar, devolve ''
    (quem chama trata o PDF como ilegível e avisa na observação).
    """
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
    except Exception:  # Tesseract ausente, PDF corrompido...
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
    if len(texto.strip()) < 40:  # PDF só com imagem/vetor, sem texto
        texto = ocr_pdf(pdf_bytes)
    return texto


def detectar_concessionaria(texto: str) -> str:
    from .alupar import classificar_documento  # import local: alupar.py importa este módulo
    from .netz import classificar_netz

    # Antes da CEMIG: o Relatório da ACE cita "CEMIG-D" como distribuidora da unidade
    if classificar_documento(texto):
        return CONCESSIONARIA_ALUPAR
    # Antes da CEMIG: a fatura NETZ cita "Nº INSTALAÇÃO CEMIG" e "Nº CLIENTE CEMIG"
    if classificar_netz(texto):
        return CONCESSIONARIA_NETZ
    t = texto.upper()
    if "CEMIG" in t:
        return "CEMIG"
    if "NETZ" in t:
        return "NETZ"
    if "VAGALUME" in t or "COMERC" in t:
        return "SOU VAGALUME / COMERC"
    if "ALUPAR" in t:
        return "ALUPAR"
    if re.search(r"\bACE\b", t) or "COMERCIALIZADORA DE ENERGIA" in t:
        return "ACE"
    return "CEMIG"


def inferir_nome_unidade(uc_numerica: str, nome_arquivo: str, texto: str) -> str:
    """Resolve nome da unidade pela UC do PDF, fallback nome do arquivo ou titular."""
    if uc_numerica in UC_PARA_UNIDADE:
        return UC_PARA_UNIDADE[uc_numerica]

    base = os.path.splitext(os.path.basename(nome_arquivo))[0]
    base_sem_uc = re.sub(r"[_\-\s]*\d{6,14}$", "", base).strip(" _-")
    if base_sem_uc and base_sem_uc.upper() not in {"FATURA", "CONTA", "CEMIG", "ENERGIA"}:
        return base_sem_uc

    m_tit = re.search(
        r"(?:EEE\s+[A-ZÀ-Ú\s]+|ETA\s+[A-ZÀ-Ú\s]+|EEAT\s+[A-ZÀ-Ú\s]+|EPAR\b)",
        texto,
        re.IGNORECASE,
    )
    if m_tit:
        return m_tit.group(0).strip().title()

    return f"UC {uc_numerica}" if uc_numerica else base


def parse_fatura_cemig(texto: str, nome_arquivo: str = "") -> Dict[str, Any]:
    """
    Parser completo CEMIG (Grupo B / Convencional B3 e Grupo A):
    - Aceita UCs de 12 ou 13 dígitos com ou sem quebra de linha
    - Lê faturas apenas com Custo de Disponibilidade (sem kWh na linha do item)
    - Separa Energia Elétrica (cativo) e Energia SCEE / Compensada GD I/II (injetado)
    - Unifica Ponta e Fora de Ponta quando aplicável
    - Soma todos os medidores (incluindo seriais com caracteres gregos)
    """
    # 1. UC prioritariamente do conteúdo do PDF (12 ou 13 dígitos)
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

    # Fallback para UC no nome do arquivo somente se não encontrada no PDF
    if not uc_numerica:
        m_fn = re.search(r"(\d{10,13})", nome_arquivo)
        if m_fn:
            uc_numerica = m_fn.group(1)
            uc_formatada = uc_numerica

    # 2. Referência e Vencimento
    referencia = normalizar_referencia(texto)
    venc_match = re.search(r"Vencimento\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", texto, re.IGNORECASE)
    vencimento = venc_match.group(1) if venc_match else ""

    # 3. Endereço completo
    end_match = re.search(
        r"((?:RUA|AV|AVENIDA|RODOVIA|ALM|ALAMEDA|PRACA|PRAÇA|TRAVESSA|ESTRADA|VIA|FAZENDA|SITIO|CHACARA)\b"
        r"[^\n]+(?:\n[^\n]+){0,2}?\n\d{5}-\d{3}\s+[A-ZÀ-Ú\s]+,\s*MG)",
        texto,
        re.IGNORECASE,
    )
    endereco = re.sub(r"\s*\n\s*", " - ", end_match.group(1).strip()) if end_match else ""

    # 4. Valor Total a Pagar
    tot_match = re.search(
        r"(?:Valor\s+a\s+pagar\s*\(R\$\)|Total\s+a\s+pagar\s*R\$)\s*([\d.,]+)",
        texto,
        re.IGNORECASE,
    )
    if not tot_match:
        tot_match = re.search(r"\bTOTAL\b[^\d\n]*([\d.,]+)", texto, re.IGNORECASE)
    valor_total = parse_brl_number(tot_match.group(1)) if tot_match else 0.0

    # 5. Itens da Fatura
    kwh_cativo = 0.0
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

    # 5a. Energia Elétrica (cativo - unifica Ponta/FP/Único)
    for m in re.finditer(
        r"Energia\s+El[ée]trica(?:\s+(?:Ponta|Fora\s+Ponta|FP|[ÚU]nico))?\s*(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        kwh_cativo += parse_brl_number(m.group(1))
        valor_cativo += parse_brl_number(m.group(3))

    # 5b. Custo de Disponibilidade (Unid e Quant vêm vazios na fatura)
    for m in re.finditer(
        r"Custo\s+de\s+Disponibilidade\s*(?:\|\s*)*([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        valor_cativo += parse_brl_number(m.group(2))

    # 5c. Energia SCEE s/ ICMS ou c/ ICMS (Consumo compensado / injetado)
    for m in re.finditer(
        r"Energia\s+SCEE[^\n|]*\s*(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        kwh_injetado += parse_brl_number(m.group(1))
        valor_injetado += parse_brl_number(m.group(3))

    # 5d. Energia compensada GD I / GD II (abate valor sem duplicar kWh)
    for m in re.finditer(
        r"Energia\s+compensada\s+GD[^\n|]*\s*(?:\|\s*)?kWh\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?([\d.,]+)\s*(?:\|\s*)?(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        valor_injetado += parse_brl_number(m.group(3))

    # 5e. CIP e Compensação DIC
    for m in re.finditer(
        r"(?:Contrib\s+Ilum\s+Publica[^\n|]*|Compensa[çc][ãa]o\s+DIC[^\n|]*)\s*(?:\|\s*)*(-?[\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        outros_valores += parse_brl_number(m.group(1))

    # 6. Consumo Medido Total (soma todos os medidores na tabela Informações Técnicas)
    kwh_medido = 0.0
    for m in re.finditer(
        r"Energia\s+kWh\s*\|\s*[^\s|]+\s*\|\s*[\d.,]+\s*\|\s*[\d.,]+\s*\|\s*[\d.,]+\s*\|\s*([\d.,]+)",
        texto,
        re.IGNORECASE,
    ):
        kwh_medido += parse_brl_number(m.group(1))

    if kwh_medido == 0.0:
        for m in re.finditer(
            r"Energia\s+kWh\s+[^\s]+\s+[\d.,]+\s+[\d.,]+\s+[\d.,]+\s+([\d.,]+)",
            texto,
            re.IGNORECASE,
        ):
            kwh_medido += parse_brl_number(m.group(1))

    # 7. Saldo atual de geração (quando informado)
    saldo_match = re.search(
        r"SALDO\s+ATUAL\s+DE\s+GERA[ÇC][ÃA]O\s*:\s*([\d.,]+)\s*kWh",
        texto,
        re.IGNORECASE,
    )
    saldo_geracao = parse_brl_number(saldo_match.group(1)) if saldo_match else 0.0

    unidade = inferir_nome_unidade(uc_numerica, nome_arquivo, texto)

    # Observação automática de divergência entre nome do arquivo e UC interna do PDF
    observacoes: List[str] = []
    m_fn_uc = re.search(r"(\d{11,13})", nome_arquivo)
    if m_fn_uc and uc_numerica and m_fn_uc.group(1) != uc_numerica:
        observacoes.append(
            f"UC do arquivo ({m_fn_uc.group(1)}) difere da UC interna do PDF ({uc_numerica})"
        )

    return {
        "arquivo": nome_arquivo,
        "concessionaria": "CEMIG",
        "uc": uc_numerica,
        "uc_formatada": uc_formatada,
        "unidade": unidade,
        "referencia": referencia,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": endereco,
        "kwh_cativo": round(kwh_cativo, 2),
        "valor_cativo": round(valor_cativo, 2),
        "kwh_injetado": round(kwh_injetado, 2),
        "valor_injetado": round(valor_injetado, 2),
        "outros_valores": round(outros_valores, 2),
        "valor_total": round(valor_total, 2),
        "kwh_medido": round(kwh_medido, 2),
        "saldo_geracao": round(saldo_geracao, 2),
        "tem_injecao": tem_injecao,
        "observacao": "; ".join(observacoes),
    }


def parse_fatura_generica(texto: str, concessionaria: str, nome_arquivo: str = "") -> Dict[str, Any]:
    """Parser para NETZ, SOU VAGALUME/COMERC, ACE e ALUPAR."""
    uc_match = re.search(
        r"(?:UC|Unidade\s+Consumidora|Instala[çc][ãa]o)\s*[:\-#]?\s*([\d.\-/]{6,20})",
        texto,
        re.IGNORECASE,
    )
    uc_formatada = uc_match.group(1).strip() if uc_match else ""
    uc_numerica = re.sub(r"\D", "", uc_formatada)

    referencia = normalizar_referencia(texto)
    venc_match = re.search(r"Vencimento\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})", texto, re.IGNORECASE)
    vencimento = venc_match.group(1) if venc_match else ""

    end_match = re.search(
        r"((?:RUA|AV|AVENIDA|RODOVIA|ALM|ALAMEDA|ESTRADA)\b[^\n]+(?:\n[^\n]+){0,2})",
        texto,
        re.IGNORECASE,
    )
    endereco = re.sub(r"\s*\n\s*", " - ", end_match.group(1).strip()) if end_match else ""

    tot_match = re.search(
        r"(?:Valor\s+Total|Total\s+a\s+Pagar|Valor\s+do\s+Documento|Valor\s+L[íi]quido)\s*[:\-]?\s*(?:R\$)?\s*([\d.,]+)",
        texto,
        re.IGNORECASE,
    )
    valor_total = parse_brl_number(tot_match.group(1)) if tot_match else 0.0

    kwh_match = re.search(
        r"(?:Energia\s+(?:Ativa|Compensada|Injetada|Contratada|Consumida)|Quantidade)\s*[:\-]?\s*([\d.,]+)\s*(?:kWh|MWh)?",
        texto,
        re.IGNORECASE,
    )
    kwh_val = parse_brl_number(kwh_match.group(1)) if kwh_match else 0.0
    if kwh_match and "MWH" in kwh_match.group(0).upper():
        kwh_val *= 1000.0

    unidade = inferir_nome_unidade(uc_numerica, nome_arquivo, texto)

    return {
        "arquivo": nome_arquivo,
        "concessionaria": concessionaria,
        "uc": uc_numerica,
        "uc_formatada": uc_formatada,
        "unidade": unidade,
        "referencia": referencia,
        "ordem_mes": ref_para_ordem_cronologica(referencia),
        "vencimento": vencimento,
        "endereco": endereco,
        "kwh_cativo": 0.0,
        "valor_cativo": 0.0,
        "kwh_injetado": round(kwh_val, 2),
        "valor_injetado": round(valor_total, 2),
        "outros_valores": 0.0,
        "valor_total": round(valor_total, 2),
        "kwh_medido": round(kwh_val, 2),
        "saldo_geracao": 0.0,
        "tem_injecao": True,
        "observacao": "",
    }


def registro_pdf_ilegivel(nome_arquivo: str) -> Dict[str, Any]:
    """PDF sem texto e sem OCR disponível: registro vazio, só com o aviso (nada de valores inventados)."""
    m = re.search(r"(\d{10,14})(?=\.[A-Za-z]+$|$)", os.path.splitext(nome_arquivo)[0] + ".pdf")
    uc = m.group(1) if m else ""
    return {
        "arquivo": nome_arquivo,
        "concessionaria": "",
        "uc": uc,
        "uc_formatada": uc,
        "unidade": inferir_nome_unidade(uc, nome_arquivo, ""),
        "referencia": "",
        "ordem_mes": "9999-99",
        "vencimento": "",
        "endereco": "",
        "kwh_cativo": None,
        "valor_cativo": None,
        "kwh_injetado": None,
        "valor_injetado": None,
        "outros_valores": None,
        "valor_total": None,
        "kwh_medido": None,
        "saldo_geracao": None,
        "tem_injecao": False,
        "observacao": "PDF sem texto e OCR indisponível (instale o Tesseract, pytesseract e pypdfium2): lançar manualmente",
    }


def processar_arquivo_pdf(pdf_bytes: bytes, nome_arquivo: str) -> Optional[Dict[str, Any]]:
    """Lê um PDF. Retorna None para documentos que não geram registro sozinhos (ex.: DANFE da ACE)."""
    texto = extrair_texto_pdf(pdf_bytes)
    if len(texto.strip()) < 40:
        return registro_pdf_ilegivel(nome_arquivo)
    conc = detectar_concessionaria(texto)
    if conc == CONCESSIONARIA_NETZ:
        from .netz import parse_fatura_netz

        return parse_fatura_netz(texto, nome_arquivo)
    if conc == CONCESSIONARIA_ALUPAR:
        from .alupar import processar_pdf_avulso

        return processar_pdf_avulso(texto, nome_arquivo)
    if conc == "CEMIG":
        return parse_fatura_cemig(texto, nome_arquivo)
    return parse_fatura_generica(texto, conc, nome_arquivo)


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


def _processar_zip(raw: bytes) -> List[Dict[str, Any]]:
    """Processa um ZIP: pastas ALUPAR/ACE (Fatura + Relatório + NF.xml) e PDFs soltos."""
    from .alupar import classificar_documento, montar_registro_alupar, papel_do_arquivo  # evita import circular

    registros: List[Dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        entradas: Dict[str, zipfile.ZipInfo] = {}
        for info in zf.infolist():
            caminho = _nome_entrada_zip(info)
            base = posixpath.basename(caminho)
            if info.is_dir() or caminho.startswith("__MACOSX/") or base.startswith("._"):
                continue
            entradas[caminho] = info

        # 1) Pacotes ALUPAR/ACE: uma pasta por unidade, com Fatura.pdf, Relatorio.pdf, DANFE.pdf e NF.xml
        pastas: Dict[str, Dict[str, str]] = {}
        for caminho in entradas:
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
                continue
            xml_bytes = zf.read(entradas[arqs["xml"]]) if "xml" in arqs else None
            registros.append(
                montar_registro_alupar(
                    textos.get("fatura", ""),
                    textos.get("relatorio", ""),
                    xml_bytes,
                    posixpath.basename(pasta),
                    arqs.get("fatura") or arqs["relatorio"],
                )
            )
            consumidos.update(arqs.values())

        # 2) Demais PDFs (CEMIG, NETZ...)
        for caminho, info in entradas.items():
            if caminho in consumidos or not caminho.lower().endswith(".pdf"):
                continue
            reg = processar_arquivo_pdf(zf.read(info), posixpath.basename(caminho))
            if reg:
                registros.append(reg)
    return registros


def processar_uploads(arquivos: List[Any]) -> List[Dict[str, Any]]:
    """Recebe lista de UploadedFile (PDF ou ZIP) e retorna registros ordenados por mês e unidade."""
    resultados: List[Dict[str, Any]] = []
    for arq in arquivos:
        nome = getattr(arq, "name", "fatura.pdf")
        raw = arq.read() if hasattr(arq, "read") else arq
        if nome.lower().endswith(".zip"):
            resultados.extend(_processar_zip(raw))
        elif nome.lower().endswith(".pdf"):
            reg = processar_arquivo_pdf(raw, nome)
            if reg:
                resultados.append(reg)

    # Ordenação cronológica por mês e alfabética por unidade
    resultados.sort(key=lambda r: (r.get("ordem_mes", "9999-99"), r.get("unidade", "").upper(), r.get("uc", "")))
    return resultados
