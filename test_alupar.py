"""Testes do parser ALUPAR / ACE (mercado livre). Textos no formato extraído pelo pypdf."""

from rg.alupar import (
    classificar_documento,
    montar_registro_alupar,
    papel_do_arquivo,
    parse_fatura_alupar,
    parse_nfe_xml,
    parse_relatorio_ace,
)
from rg.extract import detectar_concessionaria

FATURA = """Rua Gomes de Carvalho, 1.996,
Nome do cliente: Ouro Preto Servicos De
Saneamento S.a - Saneouro
Endereço da UC: Av Presidente Juscelino
Kubitschek, 717
Código da UC: 3009020983
Código de contrato: VPF_0036-24
Tipo de contrato: Preço fixo
11/12/26 R$ 26.003,99
Vencimento Valor a pagar
Outubro 108,2 MWh
Mês de consumo Consumo total
ALUP
R$ 26.003,99 - com ICMS
R$ 21.323,27 - sem ICMS
Total a Pagar: R$ 26.003,99
Em caso de dúvidas favor entrar em contato com o e-mail atendimento@alup.io"""

RELATORIO = """Relatório de Faturamento
ACE Comercializadora
out-2026
Nome do Cliente:
SANEOURO
Código:
3009020983
Mês:
out-2026
ID:
58
Resumo do Faturamento:
108,196 / MWh Montante de Energia Faturado
Estrutura Tarifária: AZUL
Classe de Tensão: A4
Distribuidora: CEMIG-D
Economia 23.171,58 (30,69%)
TUSD Encargos P 9,292 MWh R$ 185,79 R$ 1.726,36 R$ 185,79 R$ 1.726,36
TUSD Encargos FP 98,904 MWh R$ 185,79 R$ 18.375,37 R$ 185,79 R$ 18.375,37
TUSD Demanda P 230,00 kW R$ 71,13 R$ 16.359,90 R$ 35,57 R$ 8.179,95
TUSD Demanda FP 230,00 kW R$ 23,77 R$ 5.467,10 R$ 11,89 R$ 2.733,55"""

INF_CPL = (
    "ICMS ST CONFORME DECRETO No 48.456, DE 1o DE JULHO DE 2022 - DESTAQUE DOS TRIBUTOS CBS/IBS NO XML "
    "NOTA TECNICA 2025.002.V.I.30 ALTERACOES PREVISTAS NA EC 132/2023 E LC 214/2025. - {fim}"
)


def nf_xml(inf_cpl_fim="No UC 3009020983 FAZ FUNIL 99999 CX NR TABUOES.", vnf="26003.99") -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe>
<ide><nNF>5029</nNF><dhEmi>2026-11-11T00:00:00-03:00</dhEmi></ide>
<emit><xNome>ACE COMERCIALIZADORA LTDA</xNome></emit>
<det nItem="1"><prod><uCom>MWH</uCom><qCom>108.1960</qCom><vUnCom>197.0800000000</vUnCom><vProd>21323.27</vProd></prod></det>
<total><ICMSTot><vST>4680.72</vST><vProd>21323.27</vProd><vNF>{vnf}</vNF></ICMSTot></total>
<cobr><dup><nDup>001</nDup><dVenc>2026-12-11</dVenc><vDup>{vnf}</vDup></dup></cobr>
<infAdic><infCpl>{INF_CPL.format(fim=inf_cpl_fim)}</infCpl></infAdic>
</infNFe></NFe></nfeProc>""".encode("utf-8")


def test_classificacao_e_deteccao():
    assert classificar_documento(FATURA) == "fatura"
    assert classificar_documento(RELATORIO) == "relatorio"
    assert classificar_documento("DANFE\nACE COMERCIALIZADORA LTDA") == "danfe"
    assert classificar_documento("CEMIG\nReferente a NOV/2026") is None
    # O Relatório cita "CEMIG-D": não pode ser confundido com fatura da CEMIG
    assert detectar_concessionaria(RELATORIO) == "ALUPAR / ACE"
    assert detectar_concessionaria(FATURA) == "ALUPAR / ACE"
    assert papel_do_arquivo("Relatório.pdf") == "relatorio"
    assert papel_do_arquivo("NF.xml") == "xml"
    assert papel_do_arquivo("Caixa 4_agua limpa_1266531501810.pdf") is None


def test_parse_fatura():
    d = parse_fatura_alupar(FATURA)
    assert d["uc"] == "3009020983"
    assert d["contrato"] == "VPF_0036-24"
    assert d["vencimento"] == "11/12/2026"
    assert d["valor_total"] == 26003.99
    assert d["valor_sem_icms"] == 21323.27
    assert d["mes_consumo"] == 10
    assert d["mwh"] == 108.2  # o parser ainda lê, mas o registro final não usa


def test_parse_relatorio():
    d = parse_relatorio_ace(RELATORIO)
    assert d["uc"] == "3009020983"
    assert (d["mes_consumo"], d["ano_consumo"]) == (10, 2026)
    assert d["mwh"] == 108.196
    assert d["estrutura_tarifaria"] == "AZUL"
    assert (d["mwh_ponta"], d["mwh_fora_ponta"], d["demanda_kw"]) == (9.292, 98.904, 230.0)
    assert (d["economia"], d["economia_pct"]) == (23171.58, 30.69)


def test_endereco_variacoes_do_infcpl():
    casos = {
        "No UC 3009020983 FAZ FUNIL 99999 CX NR TABUOES.": ("3009020983", "FAZ FUNIL 99999 CX NR TABUOES"),
        "N. UC 3014527844 ST NOSSA SENHORA DA LAPA 1 IN, AREA RURAL.": (
            "3014527844", "ST NOSSA SENHORA DA LAPA 1 IN, AREA RURAL"),
        "No 3015193409 TRA ITACOLOMI 664 CX SARAMENHA.": ("3015193409", "TRA ITACOLOMI 664 CX SARAMENHA"),
        "Saneouro - N. UC 3009021071 ETA POCINHO 9999 CO, AREA RURAL.": (
            "3009021071", "ETA POCINHO 9999 CO, AREA RURAL"),
    }
    for fim, (uc, end) in casos.items():
        nfe = parse_nfe_xml(nf_xml(fim))
        assert (nfe["uc"], nfe["endereco"]) == (uc, end), fim
    # Nota sem UC/endereço (acontece): fica vazio, sem confundir "No 48.456" do decreto com UC
    nfe = parse_nfe_xml(nf_xml("Documento emitido conforme condicoes acordadas."))
    assert (nfe["uc"], nfe["endereco"]) == ("", "")


def test_parse_nfe():
    nfe = parse_nfe_xml(nf_xml())
    assert nfe["nota_fiscal"] == "5029"
    assert nfe["vencimento"] == "11/12/2026"
    assert nfe["emissao"] == "11/11/2026"
    assert nfe["mwh"] == 108.196
    assert nfe["preco_mwh"] == 197.08
    assert (nfe["valor_sem_icms"], nfe["icms_st"], nfe["valor_nf"]) == (21323.27, 4680.72, 26003.99)


def test_registro_completo():
    res = montar_registro_alupar(FATURA, RELATORIO, nf_xml(), "Eta Funil", "Eta Funil/Fatura.pdf")
    assert res["concessionaria"] == "ALUPAR / ACE"
    assert res["unidade"] == "Eta Funil"
    assert res["uc"] == "3009020983"
    assert res["referencia"] == "OUT/2026" and res["ordem_mes"] == "2026-10"
    assert res["vencimento"] == "11/12/2026"
    assert res["valor_total"] == 26003.99
    assert res["endereco"] == "FAZ FUNIL 99999 CX NR TABUOES"
    # Só o valor total é preenchido; consumo (kWh) vem da fatura CEMIG correspondente
    vazios = ("kwh_medido", "kwh_cativo", "valor_cativo", "kwh_injetado", "valor_injetado", "outros_valores", "saldo_geracao")
    assert all(res[k] is None for k in vazios), {k: res[k] for k in vazios}
    assert not any(k in res for k in ("mwh", "mwh_ponta", "mwh_fora_ponta"))
    assert res["observacao"] == ""


def test_divergencias_viram_observacao():
    res = montar_registro_alupar(FATURA, RELATORIO, nf_xml(vnf="26000.00"), "Eta Funil", "x")
    assert "difere da NF" in res["observacao"]
    assert res["valor_total"] == 26003.99  # vale o da Fatura (boleto)

    res = montar_registro_alupar(FATURA, "", None, "", "Fatura.pdf")
    assert res["unidade"] == "UC 3009020983"
    assert res["referencia"] == "OUT/2026"  # sem NF, o ano é inferido pelo vencimento da Fatura
    assert "Não enviado(s): Relatório, NF.xml" in res["observacao"]
    assert "Referência inferida" in res["observacao"]
    assert res["kwh_medido"] is None and res["valor_total"] == 26003.99


def test_mwh_divergente_nao_gera_observacao_nem_valor():
    # MWh da NF diferente do Relatório: irrelevante, pois os MWh da ALUPAR/ACE não são usados
    xml = nf_xml().replace(b"108.1960", b"99.0000")
    res = montar_registro_alupar(FATURA, RELATORIO, xml, "Eta Funil", "x")
    assert "MWh" not in res["observacao"]
    assert res["kwh_medido"] is None


def test_referencia_vem_do_relatorio():
    # Relatório diz out-2026; Fatura diz Setembro: vale o Relatório e a divergência é sinalizada
    fat_set = FATURA.replace("Outubro 108,2 MWh", "Setembro 108,2 MWh")
    res = montar_registro_alupar(fat_set, RELATORIO, nf_xml(), "Eta Funil", "x")
    assert res["referencia"] == "OUT/2026"
    assert "diverge entre Fatura e Relatório" in res["observacao"]


def test_planilha_deixa_consumo_em_branco():
    import io
    import openpyxl
    from rg.planilha import gerar_planilha_excel

    res = montar_registro_alupar(FATURA, RELATORIO, nf_xml(), "Eta Funil", "x")
    ws = openpyxl.load_workbook(io.BytesIO(gerar_planilha_excel([res]))).active
    linha = {ws.cell(1, c).value: ws.cell(2, c).value for c in range(1, 17)}
    assert linha["Valor Total Fatura (R$)"] == 26003.99
    for col in ("Consumo Medido (kWh)", "Consumo Cativo (kWh)", "Valor Cativo / Disp. (R$)",
                "Energia Injetada / GD (kWh)", "Valor GD Líquido (R$)", "CIP / Outros (R$)", "Saldo Geração (kWh)"):
        assert linha[col] is None, col


def test_xml_com_dtd_e_recusado():
    ruim = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><nfeProc>&a;</nfeProc>'
    assert parse_nfe_xml(ruim) == {}
    assert parse_nfe_xml(b"nao e xml") == {}


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_"):
            fn()
    print("OK - Todos os testes do parser ALUPAR/ACE passaram.")
