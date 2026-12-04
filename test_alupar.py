"""Testes ALUPAR/ACE: parsers, registro único por pasta, ZIP de várias unidades e gravação na planilha.

Rodar:  python -m pytest -q   (ou: PYTHONPATH=. python tests/test_alupar.py)
"""

import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import openpyxl  # noqa: E402
from fixtures_alupar import FATURA, RELATORIO, nf_xml  # noqa: E402
from helpers import pdf_com_texto, zip_de  # noqa: E402

from rg.alupar import (  # noqa: E402
    classificar_documento,
    montar_registro_alupar,
    papel_do_arquivo,
    parse_fatura_alupar,
    parse_nfe_xml,
    parse_relatorio_ace,
    processar_pdf_avulso,
)
from rg.config import UNIDADES_ALTA_TENSAO  # noqa: E402
from rg.extract import _nome_entrada_zip, detectar_concessionaria, processar_arquivos_upload  # noqa: E402
from rg.planilha import gerar_planilha_excel  # noqa: E402

UC_FUNIL = "3009020983"  # SNO_ETA Funil -  EEAB+Produção (Alta Tensão_Azul na ACE)
UNIDADES_ACE = {  # pasta -> (UC, nome na planilha)
    "Eta Funil": ("3009020983", "SNO_ETA Funil -  EEAB+Produção"),
    "Eta Itacolomi": ("3009021071", "SNO_ETA Itacolomi"),
    "ETA Jardim Botanico": ("3010950470", "SNO_ETA Jardim Botânico"),
    "Caixa 600": ("3015193409", "SNO_EEAT E Res. Caixa 600"),
    "Projeto Sorria": ("3010188903", "SNO_EEAT Proj. Sorria"),
    "ETA Amarantina": ("3011623150", "SNO_ETA Amarantina"),
    "Agua Limpa": ("3015305470", "SNO_Poço Água Limpa"),
    "Poco II Antonio Pereira": ("3014527844", "SNO_Poço II Antônio Pereira"),
    "Caixa 3": ("3010960217", "SNO_Sistema Produtor - Caixa 3"),
}


def _pacote(unidades=UNIDADES_ACE, prefixo="ALUPAR") -> dict:
    """Arquivos de um ZIP: uma pasta por unidade com Fatura, Relatório, DANFE e NF.xml."""
    arqs = {}
    for pasta, (uc, nome) in unidades.items():
        fat = FATURA.replace(UC_FUNIL, uc)
        estrutura = UNIDADES_ALTA_TENSAO[nome]["ace_tarifa"].split("_")[-1].upper()  # AZUL/VERDE do cadastro
        rel = RELATORIO.replace(UC_FUNIL, uc).replace("AZUL", estrutura)
        arqs[f"{prefixo}/{pasta}/Fatura.pdf"] = pdf_com_texto(fat.splitlines())
        arqs[f"{prefixo}/{pasta}/Relatório.pdf"] = pdf_com_texto(rel.splitlines())
        arqs[f"{prefixo}/{pasta}/DANFE.pdf"] = pdf_com_texto(["DANFE", "ACE COMERCIALIZADORA LTDA", "Documento Auxiliar"])
        arqs[f"{prefixo}/{pasta}/NF.xml"] = nf_xml(f"No UC {uc} FAZ FUNIL 99999 CX NR TABUOES.")
    return arqs


# ------------------------------------------------------------------ parsers

def test_classificacao_e_deteccao():
    assert classificar_documento(FATURA) == "fatura"
    assert classificar_documento(RELATORIO) == "relatorio"
    assert classificar_documento("DANFE\nACE COMERCIALIZADORA LTDA") == "danfe"
    assert classificar_documento("CEMIG\nReferente a NOV/2026") is None
    # A Fatura da ALUP não traz a palavra "ALUPAR" e o Relatório cita "CEMIG-D": nenhum pode virar CEMIG
    assert detectar_concessionaria(FATURA) == "ACE"
    assert detectar_concessionaria(RELATORIO) == "ACE"
    assert detectar_concessionaria("DANFE\nACE COMERCIALIZADORA LTDA") == "ACE"
    assert papel_do_arquivo("Relatório.pdf") == "relatorio"
    assert papel_do_arquivo("NF.xml") == "xml"
    assert papel_do_arquivo("Caixa 4_agua limpa_1266531501810.pdf") is None


def test_parse_fatura_relatorio_e_nfe():
    f = parse_fatura_alupar(FATURA)
    assert (f["uc"], f["vencimento"], f["valor_total"], f["mes_consumo"]) == (UC_FUNIL, "11/12/2026", 26003.99, 10)
    r = parse_relatorio_ace(RELATORIO)
    assert (r["uc"], r["mes_consumo"], r["ano_consumo"], r["estrutura_tarifaria"]) == (UC_FUNIL, 10, 2026, "AZUL")
    n = parse_nfe_xml(nf_xml())
    assert (n["nota_fiscal"], n["vencimento"], n["valor_nf"]) == ("5029", "11/12/2026", 26003.99)
    assert parse_nfe_xml(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><nfeProc>&a;</nfeProc>') == {}


def test_endereco_variacoes_do_infcpl():
    casos = {
        "No UC 3009020983 FAZ FUNIL 99999 CX NR TABUOES.": ("3009020983", "FAZ FUNIL 99999 CX NR TABUOES"),
        "N. UC 3014527844 ST NOSSA SENHORA DA LAPA 1 IN, AREA RURAL.": ("3014527844", "ST NOSSA SENHORA DA LAPA 1 IN, AREA RURAL"),
        "No 3015193409 TRA ITACOLOMI 664 CX SARAMENHA.": ("3015193409", "TRA ITACOLOMI 664 CX SARAMENHA"),
        "Saneouro - N. UC 3009021071 ETA POCINHO 9999 CO, AREA RURAL.": ("3009021071", "ETA POCINHO 9999 CO, AREA RURAL"),
    }
    for fim, (uc, end) in casos.items():
        nfe = parse_nfe_xml(nf_xml(fim))
        assert (nfe["uc"], nfe["endereco"]) == (uc, end), fim


# ------------------------------------------------------------------ registro único por pasta

def test_registro_completo_so_com_valor_total():
    r = montar_registro_alupar(FATURA, RELATORIO, nf_xml(), "Eta Funil", "ALUPAR/Eta Funil/Fatura.pdf")
    assert r["concessionaria"] == "ACE"
    assert r["unidade"] == "SNO_ETA Funil -  EEAB+Produção" and r["uc"] == UC_FUNIL
    # mês de referência vem do Relatório
    assert (r["referencia"], r["mes_planilha"], r["ano_planilha"], r["ordem_mes"]) == ("OUT/2026", "Outubro", 2026, "2026-10")
    assert r["valor_total"] == 26003.99 and r["vencimento"] == "11/12/2026"
    assert r["fonte_energia"] == "Mercado Livre Incentivado" and r["tarifa_modalidade"] == "Alta Tensão_Azul"
    # só o valor total: nada de consumo (o kWh vem da CEMIG correspondente) nem de composição de valor
    vazios = ("kwh_medido", "kwh_cativo", "kwh_hp", "kwh_hfp", "kwh_injetado", "saldo_geracao",
              "valor_cativo", "valor_injetado", "outros_valores")
    assert all(r[k] is None for k in vazios), {k: r[k] for k in vazios}
    assert not any(k in r for k in ("mwh", "mwh_ponta", "mwh_fora_ponta"))
    assert r["observacao"] == ""


def test_referencia_do_relatorio_e_divergencias():
    fat_set = FATURA.replace("Outubro 108,2 MWh", "Setembro 108,2 MWh")
    r = montar_registro_alupar(fat_set, RELATORIO, nf_xml(), "Eta Funil", "x")
    assert r["referencia"] == "OUT/2026" and "diverge entre Fatura e Relatório" in r["observacao"]

    r = montar_registro_alupar(FATURA, RELATORIO, nf_xml(vnf="26000.00"), "Eta Funil", "x")
    assert "difere da NF" in r["observacao"] and r["valor_total"] == 26003.99  # vale o do boleto (Fatura)

    r = montar_registro_alupar(FATURA, "", None, "", "Fatura.pdf")  # sem Relatório: ano inferido, com aviso
    assert r["referencia"] == "OUT/2026" and r["unidade"] == "SNO_ETA Funil -  EEAB+Produção"
    assert "Não enviado(s): Relatório, NF.xml" in r["observacao"] and "Referência inferida" in r["observacao"]


def test_uc_fora_do_cadastro_usa_a_pasta_e_avisa():
    r = montar_registro_alupar(FATURA.replace(UC_FUNIL, "3000000001"), RELATORIO.replace(UC_FUNIL, "3000000001"),
                               None, "Eta Nova", "x")
    assert r["unidade"] == "SNO_Eta Nova" and "não cadastrada" in r["observacao"]


def test_estrutura_tarifaria_diferente_do_cadastro_e_sinalizada():
    r = montar_registro_alupar(FATURA, RELATORIO.replace("AZUL", "VERDE"), nf_xml(), "x", "x")
    assert "Estrutura tarifária do Relatório (Verde) difere do cadastro (Alta Tensão_Azul)" in r["observacao"]


# ------------------------------------------------------------------ ZIP: 9 pastas -> 9 registros

def test_zip_de_nove_pastas_gera_nove_registros():
    registros = processar_arquivos_upload([("ALUPAR.zip", zip_de(_pacote()))])
    assert len(registros) == 9, [(r["unidade"], r["arquivo"]) for r in registros]
    assert {r["unidade"] for r in registros} == {nome for _, nome in UNIDADES_ACE.values()}
    for r in registros:
        assert r["concessionaria"] == "ACE" and r["referencia"] == "OUT/2026"
        assert r["valor_total"] == 26003.99 and r["kwh_hp"] is None and r["kwh_hfp"] is None
        assert r["unidade"] not in ("Fatura", "SNO_DANFE") and r["observacao"] == ""
    nomes = [r["unidade"].upper() for r in registros]
    assert nomes == sorted(nomes)  # ordem alfabética dentro do mês


def test_zip_misto_acento_progresso_e_pasta_de_outra_origem():
    arqs = _pacote({"Eta Funil": UNIDADES_ACE["Eta Funil"]})
    # uma fatura CEMIG qualquer na raiz e um PDF chamado "Fatura_..." que NÃO é da ALUPAR (deve seguir o fluxo normal)
    cemig = ["CEMIG", "Referente a NOV/2026", "Nº DA UNIDADE CONSUMIDORA 12.665.315.018-10", "Vencimento: 10/12/2026"]
    arqs["Poço Água Limpa_1266531501810.pdf"] = pdf_com_texto(cemig)
    arqs["CEMIG/Fatura_Poço Campestre.pdf"] = pdf_com_texto(cemig)
    msgs = []
    registros = processar_arquivos_upload([("tudo.zip", zip_de(arqs))], progresso=msgs.append)
    assert [r["concessionaria"] for r in registros].count("ACE") == 1
    assert [r["concessionaria"] for r in registros].count("CEMIG") == 2
    assert any("ALUPAR/ACE" in m for m in msgs) and msgs[0].startswith("Abrindo")


def test_nomes_com_acento_mal_codificado_no_zip():
    assert _nome_entrada_zip(zipfile.ZipInfo("Pasta/Relat#U00f3rio.pdf")) == "Pasta/Relatório.pdf"
    # UTF-8 sem o flag de UTF-8 no ZIP: o Python lê como cp437 e o nome sai corrompido
    corrompido = "Pasta/Relatório.pdf".encode("utf-8").decode("cp437")
    assert corrompido != "Pasta/Relatório.pdf"
    assert _nome_entrada_zip(zipfile.ZipInfo(corrompido)) == "Pasta/Relatório.pdf"
    # e o pacote com "Relat#U00f3rio.pdf" ainda reconhece o Relatório (mês de referência vem dele)
    arqs = {k.replace("Relatório", "Relat#U00f3rio"): v for k, v in _pacote({"Eta Funil": UNIDADES_ACE["Eta Funil"]}).items()}
    registros = processar_arquivos_upload([("a.zip", zip_de(arqs))])
    assert len(registros) == 1 and registros[0]["referencia"] == "OUT/2026"
    assert "Fatura" not in registros[0]["observacao"] and "Relatório" not in registros[0]["observacao"]


def test_pdfs_alupar_soltos():
    arqs = _pacote({"Eta Funil": UNIDADES_ACE["Eta Funil"]})
    fatura, relatorio, danfe = (arqs[f"ALUPAR/Eta Funil/{n}"] for n in ("Fatura.pdf", "Relatório.pdf", "DANFE.pdf"))
    assert processar_arquivos_upload([("Relatório.pdf", relatorio), ("DANFE.pdf", danfe)]) == []
    regs = processar_arquivos_upload([("Fatura.pdf", fatura)])
    assert len(regs) == 1 and regs[0]["valor_total"] == 26003.99 and "Não enviado(s)" in regs[0]["observacao"]
    assert processar_pdf_avulso("CEMIG qualquer", "x.pdf") is None


# ------------------------------------------------------------------ gravação na planilha

def _planilha_modelo(valor_errado=None) -> bytes:
    """Mini Controle_Energia: cabeçalho na linha 3 e a linha de Outubro (ACE) já criada, como na planilha real."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Controle_Energia"
    ws.cell(3, 2).value = "EMPRESA"
    for i, (un, dist) in enumerate([("SNO_ETA Funil -  EEAB+Produção", "ACE"), ("SNO_ETA Itacolomi", "ACE")], start=4):
        ws.cell(i, 2).value, ws.cell(i, 3).value = "Saneouro", un
        for c in (12, 13, 14):
            ws.cell(i, c).value = "Outubro"
        ws.cell(i, 15).value, ws.cell(i, 18).value = 2026, dist
        if valor_errado is not None:  # dados incorretos que devem ser corrigidos no lugar
            ws.cell(i, 28).value, ws.cell(i, 29).value, ws.cell(i, 50).value = 500.0, 111.0, valor_errado
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_planilha_corrige_linha_existente_so_com_valor_total():
    reg = montar_registro_alupar(FATURA, RELATORIO, nf_xml(), "Eta Funil", "x")
    saida = gerar_planilha_excel([reg], planilha_base_bytes=_planilha_modelo(valor_errado=1.0))
    ws = openpyxl.load_workbook(io.BytesIO(saida)).active
    assert ws.max_row == 5  # nenhuma linha nova: a existente foi corrigida
    assert ws.cell(4, 50).value == 26003.99
    assert [ws.cell(4, c).value for c in (28, 29, 30, 31)] == [None, None, None, None]
    assert (ws.cell(4, 17).value, ws.cell(4, 18).value, ws.cell(4, 19).value) == (
        "Mercado Livre Incentivado", "ACE", "Alta Tensão_Azul")
    assert ws.cell(5, 50).value == 1.0  # outra unidade: intocada


def test_planilha_nova_pasta_de_nove_unidades():
    registros = processar_arquivos_upload([("ALUPAR.zip", zip_de(_pacote()))])
    ws = openpyxl.load_workbook(io.BytesIO(gerar_planilha_excel(registros, planilha_base_bytes=_planilha_modelo()))).active
    assert ws.max_row == 3 + 9  # 2 já existiam + 7 novas
    valores = [ws.cell(r, 50).value for r in range(4, ws.max_row + 1)]
    assert valores == [26003.99] * 9


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("  ok", nome)
    print("OK - Todos os testes ALUPAR/ACE passaram.")
