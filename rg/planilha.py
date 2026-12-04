"""Atualização da planilha Controle_Energia (rg energia.xlsx) preservando fórmulas, estilos e padrão SNO_."""

import io
import re
from copy import copy
from typing import Any, Dict, List, Optional, Tuple

import openpyxl

from .config import UNIDADES_ALTA_TENSAO
from .extract import FORNECEDORES_AUXILIARES, auditar_registro_extraido

_COLUNAS_DADOS_ENTRADA = (2, 3, 12, 13, 14, 15, 17, 18, 19, 20, 28, 29, 30, 31, 50)
_REF_RELATIVA_RE = re.compile(r"(?<![A-Z0-9_$])(\$?[A-Z]{1,3})([1-9]\d*)(?!\d)")


def _deslocar_referencias_formula(formula: str, old_row: int, new_row: int) -> str:
    """Atualiza referências relativas de linha (ex.: AG767 -> AG768) mantendo referências absolutas ($A$1)."""
    if not isinstance(formula, str) or not formula.startswith("=") or old_row == new_row:
        return formula

    def _sub(match: re.Match) -> str:
        col_part, row_str = match.group(1), match.group(2)
        if int(row_str) == old_row:
            return f"{col_part}{new_row}"
        return match.group(0)

    return _REF_RELATIVA_RE.sub(_sub, formula)


def _copiar_estilo_linha(ws, src_row: int, dst_row: int, max_col: int = 64) -> None:
    """Clona estilos e fórmulas ajustando o número da linha nas referências relativas."""
    ws.row_dimensions[dst_row].height = ws.row_dimensions[src_row].height
    for col in range(1, max_col + 1):
        src = ws.cell(src_row, col)
        dst = ws.cell(dst_row, col)
        val = src.value
        if isinstance(val, str) and val.startswith("="):
            val = _deslocar_referencias_formula(val, src_row, dst_row)
        dst.value = val
        if src.has_style:
            dst.font = copy(src.font)
            dst.fill = copy(src.fill)
            dst.border = copy(src.border)
            dst.alignment = copy(src.alignment)
            dst.number_format = src.number_format


def _inserir_linha_controle_energia(ws, pos: int, template_row: int, max_col: int = 64) -> None:
    """Insere uma linha em `pos`, desloca fórmulas das linhas abaixo e aplica estilo/fórmulas do modelo."""
    max_row_antes = ws.max_row
    if pos <= max_row_antes:
        ws.insert_rows(pos, amount=1)
        for r in range(max_row_antes + 1, pos, -1):
            for col in range(1, max_col + 1):
                val = ws.cell(r, col).value
                if isinstance(val, str) and val.startswith("="):
                    ws.cell(r, col).value = _deslocar_referencias_formula(val, r - 1, r)
        src_ajustada = template_row + 1 if template_row >= pos else template_row
    else:
        src_ajustada = template_row

    _copiar_estilo_linha(ws, src_ajustada, pos, max_col=max_col)
    for col in _COLUNAS_DADOS_ENTRADA:
        ws.cell(pos, col).value = None


def _canon_conc(valor: Optional[str]) -> str:
    txt = str(valor or "").strip().upper()
    if "CEMIG" in txt:
        return "CEMIG"
    if txt in ("ACE", "ALUPAR", "ALUPAR / ACE") or "ALUPAR" in txt or re.search(r"\bACE\b", txt):
        return "ACE"
    if "NETZ" in txt:
        return "NETZ"
    if "COMERC" in txt or "VAGALUME" in txt:
        return "COMERC"
    return txt


def _chave_linha(ws, row: int) -> Tuple[str, str, str]:
    """Chave (Mês, Unidade SNO_, Distribuidora/Fonte) para localizar linhas existentes."""
    mes = str(ws.cell(row, 12).value or "").strip().lower()
    unidade = str(ws.cell(row, 3).value or "").strip()
    dist = _canon_conc(ws.cell(row, 18).value)
    return mes, unidade, dist


def _reindexar_planilha(ws, linha_inicio: int = 4) -> Tuple[Dict[Tuple[str, str, str], int], int]:
    indice: Dict[Tuple[str, str, str], int] = {}
    ultima = linha_inicio - 1
    for r in range(linha_inicio, ws.max_row + 1):
        if ws.cell(r, 3).value is not None:
            ultima = r
            indice[_chave_linha(ws, r)] = r
    return indice, ultima


def _buscar_posicao_insercao_mes(ws, mes_str: str, unidade: str, ultima_linha: int, linha_inicio: int = 4) -> int:
    """Encontra a posição alfabética dentro do bloco do mês informado; se o mês ainda não existir, vai ao final."""
    alvo_mes = mes_str.strip().lower()
    alvo_uni = unidade.strip().upper()
    ultima_do_mes = None

    for r in range(linha_inicio, ws.max_row + 1):
        uni_r = str(ws.cell(r, 3).value or "").strip()
        if not uni_r:
            continue
        mes_r = str(ws.cell(r, 12).value or "").strip().lower()
        if mes_r == alvo_mes:
            ultima_do_mes = r
            if uni_r.upper() > alvo_uni:
                return r

    if ultima_do_mes is not None:
        return ultima_do_mes + 1
    return ultima_linha + 1


def _coletar_historico_unidade(
    ws,
    unidade: str,
    conc_canon: str,
    linha_inicio: int = 4,
) -> List[Dict[str, Any]]:
    """Lê lançamentos anteriores da mesma unidade e fornecedor na aba Controle_Energia."""
    uni_alvo = unidade.strip()
    historico: List[Dict[str, Any]] = []

    for r in range(linha_inicio, ws.max_row + 1):
        uni_r = str(ws.cell(r, 3).value or "").strip()
        conc_r = _canon_conc(ws.cell(r, 18).value)
        if uni_r != uni_alvo or conc_r != conc_canon:
            continue

        val = ws.cell(r, 50).value  # Col AX = Custo Total [R$]
        if isinstance(val, (int, float)) and val > 0:
            historico.append({"valor_total": float(val)})

    return historico


def _aplicar_registro_na_linha(ws, row: int, reg: Dict[str, Any]) -> None:
    """Grava os campos medidos e financeiros na linha do padrão Controle_Energia."""
    conc = _canon_conc(reg.get("concessionaria"))
    unidade = reg.get("unidade") or ""

    ws.cell(row, 2).value = "Saneouro"
    if unidade:
        ws.cell(row, 3).value = unidade
    if reg.get("mes_planilha"):
        for col_m in (12, 13, 14):
            ws.cell(row, col_m).value = reg["mes_planilha"]
    if reg.get("ano_planilha"):
        ws.cell(row, 15).value = reg["ano_planilha"]

    if conc == "ACE":
        tarifa = UNIDADES_ALTA_TENSAO.get(unidade, {}).get("ace_tarifa", "Alta Tensão_Verde")
        ws.cell(row, 17).value = "Mercado Livre Incentivado"
        ws.cell(row, 18).value = "ACE"
        ws.cell(row, 19).value = tarifa
        ws.cell(row, 20).value = "Vermelha2"
        ws.cell(row, 28).value = None
        ws.cell(row, 29).value = None
        ws.cell(row, 30).value = None
        ws.cell(row, 31).value = None
        ws.cell(row, 50).value = reg.get("valor_total")

    elif conc in ("NETZ", "COMERC"):
        dist_nome = "NETZ" if conc == "NETZ" else "COMERC"
        ws.cell(row, 17).value = "Injeção de energia renovável (compra)"
        ws.cell(row, 18).value = dist_nome
        ws.cell(row, 19).value = "Baixa Tensão_Convencional"
        ws.cell(row, 20).value = None
        ws.cell(row, 28).value = None
        ws.cell(row, 29).value = None
        ws.cell(row, 30).value = None
        ws.cell(row, 31).value = reg.get("kwh_injetado")  # Col AE
        ws.cell(row, 50).value = reg.get("valor_total")   # Col AX

    else:
        # CEMIG: nunca preenche a coluna de consumo injetado (Col 31 / AE)
        eh_at = (
            str(reg.get("tarifa_modalidade") or "").startswith("Alta Tensão")
            or unidade in UNIDADES_ALTA_TENSAO
        )
        ws.cell(row, 18).value = "CEMIG"
        ws.cell(row, 31).value = None  # Col AE sempre vazia na linha CEMIG

        if eh_at:
            tarifa = reg.get("tarifa_modalidade") or UNIDADES_ALTA_TENSAO.get(unidade, {}).get(
                "cemig_tarifa", "Alta Tensão_Verde"
            )
            ws.cell(row, 17).value = "Mercado Livre Incentivado"
            ws.cell(row, 19).value = tarifa
            ws.cell(row, 20).value = None
            ws.cell(row, 28).value = None  # Col AB vazia na Alta Tensão
            if reg.get("kwh_hp") is not None:
                ws.cell(row, 29).value = reg["kwh_hp"]    # Col AC = Consumo HP [kWh]
            elif reg.get("_linha_espera"):
                ws.cell(row, 29).value = None
            if reg.get("kwh_hfp") is not None:
                ws.cell(row, 30).value = reg["kwh_hfp"]   # Col AD = Consumo HFP [kWh]
            elif reg.get("_linha_espera"):
                ws.cell(row, 30).value = None
        else:
            ws.cell(row, 17).value = "Mercado Cativo (GRID)"
            ws.cell(row, 19).value = "Baixa Tensão_Convencional"
            if reg.get("bandeira"):
                ws.cell(row, 20).value = reg["bandeira"]
            if reg.get("kwh_cativo") is not None:
                ws.cell(row, 28).value = reg["kwh_cativo"]  # Col AB = Consumo Cativo/B3 [kWh]
            elif reg.get("_linha_espera"):
                ws.cell(row, 28).value = None
            ws.cell(row, 29).value = None
            ws.cell(row, 30).value = None

        if reg.get("valor_total") is not None:
            ws.cell(row, 50).value = reg["valor_total"]     # Col AX = Custo Total [R$]
        elif reg.get("_linha_espera"):
            ws.cell(row, 50).value = None


def _criar_payload_espera_cemig(reg_aux: Dict[str, Any]) -> Dict[str, Any]:
    unidade = reg_aux.get("unidade") or ""
    conc_aux = _canon_conc(reg_aux.get("concessionaria"))
    eh_at = unidade in UNIDADES_ALTA_TENSAO or conc_aux == "ACE"
    tarifa = (
        UNIDADES_ALTA_TENSAO.get(unidade, {}).get("cemig_tarifa", "Alta Tensão_Verde")
        if eh_at
        else "Baixa Tensão_Convencional"
    )
    return {
        "concessionaria": "CEMIG",
        "unidade": unidade,
        "mes_planilha": reg_aux.get("mes_planilha"),
        "ano_planilha": reg_aux.get("ano_planilha"),
        "tarifa_modalidade": tarifa,
        "bandeira": None if eh_at else "Vermelha2",
        "kwh_cativo": None,
        "kwh_hp": None,
        "kwh_hfp": None,
        "kwh_injetado": None,
        "valor_total": None,
        "_linha_espera": True,
    }


def _criar_payload_espera_auxiliar(reg_cemig: Dict[str, Any]) -> Dict[str, Any]:
    unidade = reg_cemig.get("unidade") or ""
    eh_at = unidade in UNIDADES_ALTA_TENSAO or str(reg_cemig.get("tarifa_modalidade") or "").startswith("Alta Tensão")
    conc_aux = "ACE" if eh_at else "COMERC"
    return {
        "concessionaria": conc_aux,
        "unidade": unidade,
        "mes_planilha": reg_cemig.get("mes_planilha"),
        "ano_planilha": reg_cemig.get("ano_planilha"),
        "kwh_injetado": None,
        "valor_total": None,
        "_linha_espera": True,
    }


def gerar_planilha_excel(
    registros: List[Dict[str, Any]],
    planilha_base_bytes: Optional[bytes] = None,
) -> bytes:
    """Atualiza a aba Controle_Energia mantendo todas as colunas, fórmulas e formatação originais,
    com pareamento bidirecional CEMIG <-> (ACE / ALUPAR / COMERC / NETZ).
    """
    if not planilha_base_bytes:
        raise ValueError("Envie a planilha modelo rg energia.xlsx para preencher no padrão Controle_Energia.")

    wb = openpyxl.load_workbook(io.BytesIO(planilha_base_bytes))
    ws = wb["Controle_Energia"] if "Controle_Energia" in wb.sheetnames else wb.active

    indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)

    ordenados = sorted(
        registros,
        key=lambda r: (
            r.get("ordem_mes", "9999-99"),
            str(r.get("unidade") or "").upper(),
            0 if _canon_conc(r.get("concessionaria")) == "CEMIG" else 1,
        ),
    )

    for reg in ordenados:
        mes_str = (reg.get("mes_planilha") or "").strip().lower()
        unidade = (reg.get("unidade") or "").strip()
        conc = _canon_conc(reg.get("concessionaria"))

        historico = _coletar_historico_unidade(ws, unidade=unidade, conc_canon=conc)
        auditar_registro_extraido(reg, historico_uc=historico)

        row_cemig = indice_linhas.get((mes_str, unidade, "CEMIG"))
        row_aux = None
        for aux_tipo in ("ACE", "NETZ", "COMERC"):
            if (mes_str, unidade, aux_tipo) in indice_linhas:
                row_aux = indice_linhas[(mes_str, unidade, aux_tipo)]
                break

        if conc == "CEMIG":
            tem_gd = bool(
                reg.get("tem_injecao")
                or reg.get("tem_injetada")
                or (isinstance(reg.get("kwh_injetado"), (int, float)) and reg["kwh_injetado"] > 0)
            )
            reg["kwh_injetado"] = None

            if row_cemig is None:
                pos_cemig = (
                    row_aux
                    if row_aux is not None
                    else _buscar_posicao_insercao_mes(ws, mes_str, unidade, ultima_linha_preenchida)
                )
                tpl = max(4, min(pos_cemig - 1, ultima_linha_preenchida))
                _inserir_linha_controle_energia(ws, pos_cemig, template_row=tpl)
                row_cemig = pos_cemig
                indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)
                if row_aux is not None:
                    row_aux += 1

            _aplicar_registro_na_linha(ws, row_cemig, reg)
            indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)

            if tem_gd and row_aux is None:
                pos_aux = row_cemig + 1
                _inserir_linha_controle_energia(ws, pos_aux, template_row=row_cemig)
                _aplicar_registro_na_linha(ws, pos_aux, _criar_payload_espera_auxiliar(reg))
                indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)

        elif conc in ("ACE", "NETZ", "COMERC"):
            if row_cemig is None:
                pos_cemig = (
                    row_aux
                    if row_aux is not None
                    else _buscar_posicao_insercao_mes(ws, mes_str, unidade, ultima_linha_preenchida)
                )
                tpl = max(4, min(pos_cemig - 1, ultima_linha_preenchida))
                _inserir_linha_controle_energia(ws, pos_cemig, template_row=tpl)
                _aplicar_registro_na_linha(ws, pos_cemig, _criar_payload_espera_cemig(reg))
                row_cemig = pos_cemig
                indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)
                if row_aux is not None:
                    row_aux += 1

            if row_aux is None:
                pos_aux = row_cemig + 1
                _inserir_linha_controle_energia(ws, pos_aux, template_row=row_cemig)
                row_aux = pos_aux

            _aplicar_registro_na_linha(ws, row_aux, reg)
            indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)

        else:
            row_alvo = indice_linhas.get((mes_str, unidade, conc))
            if row_alvo is None:
                row_alvo = _buscar_posicao_insercao_mes(ws, mes_str, unidade, ultima_linha_preenchida)
                tpl = max(4, min(row_alvo - 1, ultima_linha_preenchida))
                _inserir_linha_controle_energia(ws, row_alvo, template_row=tpl)
            _aplicar_registro_na_linha(ws, row_alvo, reg)
            indice_linhas, ultima_linha_preenchida = _reindexar_planilha(ws, linha_inicio=4)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _localizar_par_uc_mes(
    ws,
    uc: str,
    competencia: str,
    col_uc: int,
    col_mes: int,
    col_fornecedor: int,
    linha_inicio: int = 2,
) -> Tuple[Optional[int], Optional[int]]:
    """Retorna (row_cemig, row_auxiliar) para a mesma UC e competência."""
    row_cemig = None
    row_aux = None
    uc_alvo = str(uc).strip()
    mes_alvo = str(competencia).strip().upper()

    for r in range(linha_inicio, ws.max_row + 1):
        uc_atual = str(ws.cell(r, col_uc).value or "").strip()
        mes_atual = str(ws.cell(r, col_mes).value or "").strip().upper()
        if uc_atual != uc_alvo or mes_atual != mes_alvo:
            continue

        tipo = _canon_conc(ws.cell(r, col_fornecedor).value)
        if tipo == "CEMIG" and row_cemig is None:
            row_cemig = r
        elif tipo in FORNECEDORES_AUXILIARES and row_aux is None:
            row_aux = r

    return row_cemig, row_aux


def _montar_payload_espera_cemig(registro_aux: Dict[str, Any], depara_uc: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    info = depara_uc or {}
    return {
        "fornecedor": "CEMIG",
        "empresa": registro_aux.get("empresa") or "Saneouro",
        "uc": registro_aux["uc"],
        "unidade": registro_aux.get("unidade") or info.get("unidade"),
        "endereco": registro_aux.get("endereco") or info.get("endereco"),
        "competencia": registro_aux["competencia"],
        "tarifa": registro_aux.get("tarifa") or info.get("tarifa"),
        "consumo_kwh": None,
        "consumo_hp": None,
        "consumo_hfp": None,
        "consumo_injetado": None,
        "valor_total": None,
        "tem_injetada": True,
        "status_observacao": "Aguardando CEMIG (criada via guia auxiliar)",
    }


def _montar_payload_espera_auxiliar(registro_cemig: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "fornecedor": registro_cemig.get("fornecedor_gd") or "GD / AUXILIAR",
        "empresa": registro_cemig.get("empresa") or "Saneouro",
        "uc": registro_cemig["uc"],
        "unidade": registro_cemig.get("unidade"),
        "endereco": registro_cemig.get("endereco"),
        "competencia": registro_cemig["competencia"],
        "tarifa": registro_cemig.get("tarifa"),
        "consumo_kwh": None,
        "consumo_injetado": None,
        "valor_total": None,
        "status_observacao": "Guia auxiliar GD (aguardando fatura)",
    }


def gravar_registro_com_pareamento(
    ws,
    registro: Dict[str, Any],
    cols: Dict[str, int],
    fn_inserir_linha_unitaria,
    fn_preencher_linha,
    fn_buscar_posicao_alfabetica,
    depara_uc: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Orquestra inserção/atualização garantindo o pareamento CEMIG <-> Auxiliar."""
    fornecedor = _canon_conc(registro.get("fornecedor") or registro.get("concessionaria"))
    uc = str(registro["uc"]).strip()
    competencia = str(registro["competencia"]).strip()

    row_cemig, row_aux = _localizar_par_uc_mes(
        ws=ws,
        uc=uc,
        competencia=competencia,
        col_uc=cols["uc"],
        col_mes=cols["competencia"],
        col_fornecedor=cols["fornecedor"],
    )

    if fornecedor == "CEMIG":
        registro["consumo_injetado"] = None

        if row_cemig is not None:
            fn_preencher_linha(ws, row_cemig, registro, preservar_existentes=False)
        else:
            pos_cemig = row_aux if row_aux is not None else fn_buscar_posicao_alfabetica(ws, registro)
            fn_inserir_linha_unitaria(ws, pos_cemig)
            fn_preencher_linha(ws, pos_cemig, registro, preservar_existentes=False)
            row_cemig = pos_cemig
            if row_aux is not None:
                row_aux += 1

        if (registro.get("tem_injetada") or registro.get("tem_injecao")) and row_aux is None:
            pos_aux = row_cemig + 1
            fn_inserir_linha_unitaria(ws, pos_aux)
            payload_aux = _montar_payload_espera_auxiliar(registro)
            fn_preencher_linha(ws, pos_aux, payload_aux, preservar_existentes=False)

    elif fornecedor in FORNECEDORES_AUXILIARES:
        if row_cemig is None:
            pos_cemig = row_aux if row_aux is not None else fn_buscar_posicao_alfabetica(ws, registro)
            fn_inserir_linha_unitaria(ws, pos_cemig)
            payload_cemig = _montar_payload_espera_cemig(registro, depara_uc=depara_uc)
            fn_preencher_linha(ws, pos_cemig, payload_cemig, preservar_existentes=False)
            row_cemig = pos_cemig
            if row_aux is not None:
                row_aux += 1

        if row_aux is not None:
            fn_preencher_linha(ws, row_aux, registro, preservar_existentes=False)
        else:
            pos_aux = row_cemig + 1
            fn_inserir_linha_unitaria(ws, pos_aux)
            fn_preencher_linha(ws, pos_aux, registro, preservar_existentes=False)

    return registro


def auditar_formulas_planilha(
    ws,
    col_identificador: int = 3,
    cols_formulas: Tuple[int, ...] = (33, 34, 35),  # AG, AH, AI
    linha_inicio: int = 4,
) -> List[str]:
    """Verifica se todas as linhas ativas mantêm fórmulas íntegras nas colunas AG, AH e AI."""
    erros: List[str] = []

    for r in range(linha_inicio, ws.max_row + 1):
        if not ws.cell(r, col_identificador).value:
            continue

        for col in cols_formulas:
            val = ws.cell(r, col).value
            if not isinstance(val, str) or not val.startswith("="):
                erros.append(f"Linha {r}, col {col}: fórmula ausente ({val!r})")
                continue

            if any(err in val for err in ("#REF!", "#VALUE!", "#NAME?", "#N/A")):
                erros.append(f"Linha {r}, col {col}: erro de referência ({val})")
                continue

            refs_relativas = {
                int(m) for m in re.findall(r"\$?[A-Z]{1,3}(?<!\$)(\d+)", val)
            }
            if refs_relativas and refs_relativas != {r}:
                erros.append(
                    f"Linha {r}, col {col}: fórmula desalinhada ({val} -> linhas {refs_relativas})"
                )

    return erros


def gerar_resumo_conciliacao(
    ws,
    competencia: Optional[str] = None,
    linha_inicio: int = 4,
) -> Dict[str, List[str]]:
    """Consolida pendências (CEMIG em espera vs. guias auxiliares em espera) na aba Controle_Energia."""
    mes_alvo = str(competencia or "").strip().lower()
    cemig_em_espera: List[str] = []
    auxiliares_em_espera: List[str] = []

    for r in range(linha_inicio, ws.max_row + 1):
        unidade = str(ws.cell(r, 3).value or "").strip()
        if not unidade:
            continue
        mes_r = str(ws.cell(r, 12).value or "").strip().lower()
        ano_r = str(ws.cell(r, 15).value or "").strip()
        if mes_alvo and mes_r != mes_alvo:
            continue

        forn = _canon_conc(ws.cell(r, 18).value)
        valor = ws.cell(r, 50).value
        sufixo_mes = f" ({ws.cell(r, 12).value}/{ano_r})" if ano_r else ""
        label = f"{unidade}{sufixo_mes}"

        if forn == "CEMIG" and valor in (None, ""):
            cemig_em_espera.append(label)
        elif forn in FORNECEDORES_AUXILIARES and valor in (None, ""):
            auxiliares_em_espera.append(label)

    return {
        "cemig_em_espera": cemig_em_espera,
        "auxiliares_em_espera": auxiliares_em_espera,
    }
