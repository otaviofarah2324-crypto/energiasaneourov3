"""Textos/XML de exemplo de um pacote ALUPAR/ACE (formato extraído pelo pypdf)."""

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
