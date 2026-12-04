"""Aplicação Streamlit — Controle de Energia SANEOURO (Controle_Energia)."""

import pandas as pd
import streamlit as st

from rg.extract import processar_arquivos_upload
from rg.planilha import gerar_planilha_excel

st.set_page_config(
    page_title="Controle de Energia — SANEOURO",
    page_icon="⚡",
    layout="wide",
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
        help="Aceita múltiplos PDFs individuais ou arquivos .zip contendo faturas.",
    )

if faturas_files:
    uploads = [(f.name, f.read()) for f in faturas_files]
    with st.spinner("Processando faturas e aplicando OCR quando necessário..."):
        registros = processar_arquivos_upload(uploads)

    if not registros:
        st.warning("Nenhum PDF válido foi encontrado nos arquivos enviados.")
    else:
        st.subheader(f"Faturas extraídas ({len(registros)})")
        df = pd.DataFrame(registros)
        colunas_exibir = [
            "unidade",
            "uc",
            "concessionaria",
            "fonte_energia",
            "tarifa_modalidade",
            "bandeira",
            "mes_planilha",
            "ano_planilha",
            "kwh_cativo",
            "kwh_hp",
            "kwh_hfp",
            "kwh_injetado",
            "valor_total",
            "observacao",
            "arquivo",
        ]
        colunas_presentes = [c for c in colunas_exibir if c in df.columns]
        df_editado = st.data_editor(
            df[colunas_presentes],
            use_container_width=True,
            num_rows="dynamic",
            key="editor_faturas",
        )

        # Reconstrói lista de registros preservando ordem_mes para preenchimento
        registros_finais = df_editado.where(pd.notnull(df_editado), None).to_dict(orient="records")
        for idx, reg in enumerate(registros_finais):
            if idx < len(registros):
                reg["ordem_mes"] = registros[idx].get("ordem_mes", "9999-99")

        if planilha_file is not None:
            try:
                excel_atualizado = gerar_planilha_excel(
                    registros_finais,
                    planilha_base_bytes=planilha_file.getvalue(),
                )
                st.success("Planilha Controle_Energia atualizada com sucesso!")
                st.download_button(
                    label="⬇️ Baixar rg energia.xlsx atualizado",
                    data=excel_atualizado,
                    file_name="rg energia_atualizado.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                )
            except Exception as exc:
                st.error(f"Erro ao atualizar a planilha: {exc}")
        else:
            st.info("Envie a planilha modelo **rg energia.xlsx** acima para habilitar o download atualizado.")
