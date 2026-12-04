"""Aplicação Streamlit — Controle de Energia SANEOURO (Controle_Energia)."""

import importlib
import io
import re
import sys
from datetime import datetime
from pathlib import Path

import openpyxl
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Controle de Energia — SANEOURO",
    page_icon="⚡",
    layout="wide",
)


def _importar_rg():
    from rg.extract import processar_arquivos_upload
    from rg.planilha import (
        auditar_formulas_planilha,
        gerar_planilha_excel,
        gerar_resumo_conciliacao,
    )

    return (
        processar_arquivos_upload,
        gerar_planilha_excel,
        auditar_formulas_planilha,
        gerar_resumo_conciliacao,
    )


def _carregar_rg():
    """Importa o pacote `rg`.

    Na nuvem, depois de um `git push` o Streamlit pode manter em memória uma versão antiga de
    `rg/extract.py` e falhar com "cannot import name ...". Nesse caso descarta o cache do pacote
    e tenta de novo, sem precisar reiniciar o app.
    """
    try:
        return _importar_rg()
    except ImportError:
        for nome in [m for m in sys.modules if m == "rg" or m.startswith("rg.")]:
            del sys.modules[nome]
        importlib.invalidate_caches()
        return _importar_rg()


def _mostrar_diagnostico(exc: ImportError) -> None:
    """O Streamlit Cloud esconde a mensagem do erro; aqui ela aparece junto com a versão publicada."""
    st.error("Não foi possível carregar o pacote `rg`: o código publicado está desatualizado ou incompleto.")
    st.code(f"{type(exc).__name__}: {exc}")
    pasta = Path(__file__).resolve().parent / "rg"
    linhas = []
    for arq in sorted(pasta.glob("*.py")):
        info = arq.stat()
        quando = datetime.fromtimestamp(info.st_mtime).strftime("%d/%m/%Y %H:%M")
        linhas.append(f"{arq.name:<14} {info.st_size:>7} bytes   {quando}")
    extract = pasta / "extract.py"
    if extract.exists():
        funcoes = re.findall(r"^def (processar\w*)", extract.read_text(encoding="utf-8", errors="replace"), re.M)
        linhas.append("")
        linhas.append("funções processar_* em rg/extract.py: " + (", ".join(funcoes) or "nenhuma"))
        linhas.append("o app.py espera: processar_arquivos_upload")
    st.code("\n".join(linhas) or "pasta rg/ não encontrada")
    st.info(
        "Confira no repositório se `rg/extract.py` é a versão que contém `processar_arquivos_upload` "
        "(`git status` e `git push`) e, depois, use **Manage app → Reboot app**."
    )


try:
    (
        processar_arquivos_upload,
        gerar_planilha_excel,
        auditar_formulas_planilha,
        gerar_resumo_conciliacao,
    ) = _carregar_rg()
except ImportError as exc:
    _mostrar_diagnostico(exc)
    st.stop()

from rg.config import MESES_NUM, UC_PARA_UNIDADE  # noqa: E402  (pacote já validado acima)

UNIDADES_CONHECIDAS = set(UC_PARA_UNIDADE.values())


@st.cache_data(show_spinner="Atualizando a planilha...")
def _gerar_excel(planilha_bytes: bytes, registros: list) -> bytes:
    """Cache: o Streamlit reexecuta o script a cada clique e abrir a planilha leva alguns segundos."""
    return gerar_planilha_excel(registros, planilha_base_bytes=planilha_bytes)


def _assinatura(arquivos) -> tuple:
    """Identifica o conjunto de arquivos enviados, para saber se a análise ficou desatualizada."""
    return tuple((f.name, f.size) for f in arquivos)


def _ordem_mes(reg: dict) -> str:
    """'2026-10' a partir de mes_planilha/ano_planilha (a tabela é editável: não depende da posição da linha)."""
    mes = MESES_NUM.get(str(reg.get("mes_planilha") or "").strip().upper())
    try:
        ano = int(reg.get("ano_planilha"))
    except (TypeError, ValueError):
        return "9999-99"
    return f"{ano}-{mes:02d}" if mes else "9999-99"


def _registros_da_tabela(df_editado: pd.DataFrame) -> list:
    registros = df_editado.astype(object).where(pd.notnull(df_editado), None).to_dict(orient="records")
    for reg in registros:
        if isinstance(reg.get("ano_planilha"), float) and reg["ano_planilha"].is_integer():
            reg["ano_planilha"] = int(reg["ano_planilha"])
        reg["ordem_mes"] = _ordem_mes(reg)
    return registros


def _executar_analise(faturas_files) -> None:
    """Lê os PDFs/ZIPs enviados e guarda o resultado na sessão (roda só ao clicar em Iniciar análise)."""
    uploads = [(f.name, f.getvalue()) for f in faturas_files]
    try:
        with st.status("Analisando faturas (OCR automático quando o PDF não tem texto)...", expanded=True) as status:
            registros = processar_arquivos_upload(uploads, progresso=status.write)
            status.update(label=f"Análise concluída: {len(registros)} registro(s)", state="complete", expanded=False)
    except Exception as exc:  # arquivo corrompido, ZIP inválido...
        st.error(f"Erro durante a análise: {exc}")
        st.session_state.pop("analise", None)
        return
    anterior = st.session_state.get("analise", {})
    st.session_state["analise"] = {
        "registros": registros,
        "assinatura": _assinatura(faturas_files),
        "id": anterior.get("id", 0) + 1,  # muda a chave do editor: edições de uma análise não vazam para a outra
    }


def _renderizar_painel_auditoria(excel_atualizado: bytes, registros_finais: list) -> bool:
    """Exibe integridade de fórmulas, alertas de OCR/histórico e pendências de pareamento."""
    wb = openpyxl.load_workbook(io.BytesIO(excel_atualizado))
    ws = wb["Controle_Energia"] if "Controle_Energia" in wb.sheetnames else wb.active

    meses_lote = sorted({str(r.get("mes_planilha") or "").strip() for r in registros_finais if r.get("mes_planilha")})
    comp_titulo = ", ".join(meses_lote) if meses_lote else "Lote atual"

    st.divider()
    st.subheader(f"Auditoria e Fechamento — {comp_titulo}")

    # 1. Validação estrutural das fórmulas (colunas AG, AH, AI)
    erros_formulas = auditar_formulas_planilha(ws, col_identificador=3)
    if erros_formulas:
        st.error(
            f"Foram detectados {len(erros_formulas)} erro(s) de fórmula após a inserção de linhas. "
            "Revise antes de substituir a planilha oficial:"
        )
        for erro in erros_formulas:
            st.code(erro, language="text")
    else:
        st.success("Fórmulas das colunas AG, AH e AI validadas sem desalinhamento.")

    # 2. Consolidação de pendências (CEMIG em espera vs. guias auxiliares GD em espera)
    cemig_espera: list[str] = []
    aux_espera: list[str] = []
    if meses_lote:
        for mes_ref in meses_lote:
            res = gerar_resumo_conciliacao(ws, competencia=mes_ref)
            cemig_espera.extend(res["cemig_em_espera"])
            aux_espera.extend(res["auxiliares_em_espera"])
    else:
        res = gerar_resumo_conciliacao(ws)
        cemig_espera = res["cemig_em_espera"]
        aux_espera = res["auxiliares_em_espera"]

    com_alerta = [
        r for r in registros_finais
        if r.get("precisa_revisao") or "[ALERTA]" in str(r.get("observacao") or "")
    ]

    m1, m2, m3 = st.columns(3)
    m1.metric("CEMIG em espera (manual)", len(cemig_espera))
    m2.metric("Guias auxiliares GD em espera", len(aux_espera))
    m3.metric("Alertas de revisão (OCR)", len(com_alerta))

    if com_alerta:
        st.warning("Registros sinalizados para conferência de leitura/OCR:")
        df_alertas = pd.DataFrame(
            [
                {
                    "Unidade": r.get("unidade") or "-",
                    "UC": r.get("uc") or "-",
                    "Concessionária": r.get("concessionaria") or "-",
                    "Valor Total (R$)": r.get("valor_total"),
                    "Observação / Alerta": r.get("observacao") or "",
                }
                for r in com_alerta
            ]
        )
        st.dataframe(df_alertas, use_container_width=True, hide_index=True)

    col_e, col_d = st.columns(2)
    with col_e:
        with st.expander(
            f"Linhas CEMIG criadas em espera ({len(cemig_espera)})",
            expanded=bool(cemig_espera),
        ):
            if cemig_espera:
                st.caption("Receberam ACE/ALUPAR/COMERC/NETZ e aguardam dados da CEMIG:")
                for item in sorted(cemig_espera):
                    st.markdown(f"- `{item}`")
            else:
                st.write("Nenhuma linha CEMIG pendente.")

    with col_d:
        with st.expander(
            f"Guias auxiliares GD em espera ({len(aux_espera)})",
            expanded=bool(aux_espera),
        ):
            if aux_espera:
                st.caption("CEMIG com energia injetada detectada aguardando fatura da geradora:")
                for item in sorted(aux_espera):
                    st.markdown(f"- `{item}`")
            else:
                st.write("Nenhuma guia auxiliar pendente.")

    return len(erros_formulas) == 0


def _mostrar_resultados(analise: dict, planilha_file) -> None:
    registros = analise["registros"]
    if not registros:
        st.warning("Nenhum PDF válido foi encontrado nos arquivos enviados.")
        return

    st.subheader(f"Faturas extraídas ({len(registros)})")
    df = pd.DataFrame(registros)
    colunas_exibir = [
        "unidade", "uc", "concessionaria", "fonte_energia", "tarifa_modalidade", "bandeira",
        "mes_planilha", "ano_planilha", "kwh_cativo", "kwh_hp", "kwh_hfp", "kwh_injetado",
        "valor_total", "observacao", "arquivo",
    ]
    colunas_presentes = [c for c in colunas_exibir if c in df.columns]
    df_editado = st.data_editor(
        df[colunas_presentes],
        use_container_width=True,
        num_rows="dynamic",
        key=f"editor_faturas_{analise['id']}",
    )
    registros_finais = _registros_da_tabela(df_editado)

    com_obs = sum(1 for r in registros_finais if r.get("observacao"))
    if com_obs:
        st.info(f"{com_obs} registro(s) com observação: confira a coluna **observacao** antes de baixar.")
    fora_cadastro = sorted({r.get("unidade") for r in registros_finais if r.get("unidade") and r["unidade"] not in UNIDADES_CONHECIDAS})
    if fora_cadastro:
        st.warning("Unidades fora do cadastro (viram linhas novas na planilha): " + ", ".join(map(str, fora_cadastro)))
    completos, incompletos = [], []
    for r in registros_finais:
        (completos if r.get("mes_planilha") and r.get("unidade") else incompletos).append(r)
    if incompletos:
        st.warning(
            f"{len(incompletos)} registro(s) sem unidade ou mês de referência não serão gravados. "
            "Preencha **unidade** e **mes_planilha**/**ano_planilha** na tabela para incluí-los."
        )

    if planilha_file is None:
        st.info("Envie a planilha modelo **rg energia.xlsx** acima para habilitar o download atualizado.")
        return
    try:
        excel_atualizado = _gerar_excel(planilha_file.getvalue(), completos)
    except Exception as exc:
        st.error(f"Erro ao atualizar a planilha: {exc}")
        return

    planilha_integra = _renderizar_painel_auditoria(excel_atualizado, completos)
    st.success("Planilha Controle_Energia atualizada com sucesso!")
    st.download_button(
        label="⬇️ Baixar rg energia.xlsx atualizado",
        data=excel_atualizado,
        file_name="rg energia_atualizado.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary" if planilha_integra else "secondary",
    )


st.title("⚡ Controle de Energia — SANEOURO")
st.caption(
    "Extração automática de faturas (CEMIG Grupo B/A com HP e HFP + OCR, NETZ, COMERC e ALUPAR/ACE) "
    "e atualização fiel da aba **Controle_Energia**."
)

col_esq, col_dir = st.columns([1, 1])

with col_esq:
    planilha_file = st.file_uploader(
        "1. Planilha modelo (rg energia.xlsx)",
        type=["xlsx"],
        help="Envie a planilha oficial com a aba Controle_Energia.",
    )

with col_dir:
    faturas_files = st.file_uploader(
        "2. Faturas em PDF ou pacotes ZIP",
        type=["pdf", "zip"],
        accept_multiple_files=True,
        help="Aceita múltiplos PDFs individuais ou arquivos .zip. Pacotes ALUPAR/ACE: uma pasta por unidade "
        "(Fatura, Relatório, DANFE e NF.xml).",
    )

iniciar = st.button(
    "▶️ Iniciar análise",
    type="primary",
    disabled=not faturas_files,
    use_container_width=True,
    help="Lê as faturas enviadas. Nada é processado antes deste clique.",
)
if iniciar:
    _executar_analise(faturas_files)

analise = st.session_state.get("analise")
if not faturas_files:
    st.info("Envie as faturas (PDF ou ZIP) para habilitar a análise.")
elif analise is None:
    st.info(f"{len(faturas_files)} arquivo(s) pronto(s). Clique em **Iniciar análise**.")
elif analise["assinatura"] != _assinatura(faturas_files):
    st.warning("Os arquivos enviados mudaram desde a última análise. Clique em **Iniciar análise** para atualizar.")
else:
    _mostrar_resultados(analise, planilha_file)
