"""Aplicação Streamlit - Controle de Energia SANEOURO (CEMIG Grupo B/A, NETZ, COMERC, ACE, ALUPAR)."""

import pandas as pd
import streamlit as st

from rg.extract import processar_uploads
from rg.planilha import gerar_planilha_excel

st.set_page_config(page_title="Controle de Energia SANEOURO", layout="wide")
st.title("Controle de Energia SANEOURO — Leitor de Faturas")
st.caption("Suporte a CEMIG (Convencional B3, Custo de Disponibilidade, GD I/II), NETZ (inclusive PDF sem texto, via OCR), COMERC/Vagalume, ACE e ALUPAR.")

col1, col2 = st.columns(2)
with col1:
    arquivos_faturas = st.file_uploader(
        "Envie as faturas em PDF ou arquivo ZIP",
        type=["pdf", "zip"],
        accept_multiple_files=True,
    )
with col2:
    planilha_existente = st.file_uploader(
        "Planilha base existente (opcional, para acrescentar linhas)",
        type=["xlsx"],
        accept_multiple_files=False,
    )

if arquivos_faturas:
    registros = processar_uploads(arquivos_faturas)
    if not registros:
        st.warning("Nenhuma fatura válida foi encontrada nos arquivos enviados.")
    else:
        df = pd.DataFrame(registros)
        # ALUPAR/ACE traz só o valor total e NETZ só kWh injetado + total: o que não se aplica vem vazio (None) e não entra nas somas
        for col in ("kwh_medido", "kwh_cativo", "valor_cativo", "kwh_injetado", "valor_injetado", "outros_valores", "valor_total"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        st.success(f"{len(registros)} fatura(s) lida(s) com sucesso.")

        alertas = [r for r in registros if r.get("observacao")]
        for al in alertas:
            st.warning(f"**{al['arquivo']}**: {al['observacao']}")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Faturado", f"R$ {df['valor_total'].sum():,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
        c2.metric("Cativo / Disp. (R$)", f"R$ {df['valor_cativo'].sum():,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
        c3.metric("Consumo Cativo (kWh)", f"{df['kwh_cativo'].sum():,.0f}".replace(",", "."))
        c4.metric("Energia Injetada GD (kWh)", f"{df['kwh_injetado'].sum():,.0f}".replace(",", "."))

        exibir_cols = [
            "referencia", "unidade", "uc_formatada", "concessionaria", "vencimento",
            "kwh_medido", "kwh_cativo", "valor_cativo", "kwh_injetado", "valor_injetado",
            "outros_valores", "valor_total", "endereco", "arquivo", "observacao",
        ]
        st.dataframe(df[exibir_cols], use_container_width=True, hide_index=True)

        base_bytes = planilha_existente.read() if planilha_existente else None
        excel_bytes = gerar_planilha_excel(registros, base_bytes)

        st.download_button(
            label="Baixar Planilha Excel Atualizada (.xlsx)",
            data=excel_bytes,
            file_name="controle_energia_saneouro.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
