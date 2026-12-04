"""Testes do parser NETZ (energia injetada). Textos no formato extraído pelo pypdf e pelo OCR."""

import io
import os
import shutil
import zipfile

from rg.extract import detectar_concessionaria, processar_arquivo_pdf, processar_uploads, registro_pdf_ilegivel
from rg.netz import classificar_netz, parse_fatura_netz

AQUI = os.path.dirname(__file__)
PDF_COM_TEXTO = os.path.join(AQUI, "fixtures", "netz_com_texto_1205249501824.pdf")
PDF_SEM_TEXTO = os.path.join(AQUI, "fixtures", "netz_sem_texto_1210570801845.pdf")

# PDF com texto (pypdf): Poço Ginásio Santa Rita, OUT/26
TEXTO = """(31) 3268-9333 (WhatsApp)
www.netzenergia.com.br
contato@netzenergia.com.br
MÊS DE REFERÊNCIA
OUT/26
VENCIMENTO
27/11/2026
VALOR A PAGAR
R$ 8.406,32
Informações do Cliente
Cliente: OURO PRETO SERV SANEA S A SANEOURO CNPJ: 35.1**.***/****-**
Endereço: Rua Vereador Julio Fortes 1 CX
Cidade/UF: Ouro Preto/MG CEP: 35419-000
Nº CLIENTE CEMIG
7202193599
Nº INSTALAÇÃO CEMIG
12.052.495.018-24
CLASSE
TRIFÁSICO
MODALIDADE TARIFÁRIA
CONVENCIONAL B3
Nº DA FATURA
80039754
DETALHAMENTO DA FATURA
ITENS DA FATURA UNIDADE QUANTIDADE TARIFA VALOR (R$)
   ENERGIA INJETADA NETZ kWh 10.180,00 R$ 1,14690 R$ 11.675,45
  DESCONTO PLANO CLIENTE NETZ 28% R$ 0,32113 - R$ 3.269,13
TOTAL CLIENTE NETZ R$ 8.406,32
Você economizou nos últimos 12 meses com a NETZ R$ 38.414,59
Histórico de Economia NETZ em reais
Nº INSTALAÇÃO CEMIG
12.052.495.018-24
Nº FATURA NETZ
80039754
MÊS DE REFERÊNCIA
OUT/26
VENCIMENTO
27/11/2026
VALOR A PAGAR
R$ 8.406,32
PAGAMENTO VIA PIX
 Beneficiário: Consórcio Cuicuros, Minduri - Minas Gerais, CNPJ 40.784.640/0001-54
03399.02454 88200.010085 23481.101014 6 16430000840632
"""

# PDF sem texto (OCR, sem acentos, sem a faixa laranja do desconto): Poço Riacho, com Saldos Anteriores
TEXTO_OCR = """y 4 (31) 3268-9333 (WhatsApp) “
y a www.netzenergia.com.br ;
SUA ENERGIA PLANTA O FUTURO contato@netzenergia.com.br SS )
rr | MES DE REFERENCIA @ VENCIMENTO 9S VALOR A PAGAR
OUT/26 27/11/2026 R$ 3.067,49
Informagées do Cliente
Cliente: OURO PRETO SERV SANEA S A SANEOURO CNP): TI} YRS
Endereco: Poasec o Riacho SA Tio do R 99999
Cidade/UF: Ouro Preto/MG CEP: 35417-000
N° CLIENTE CEMIG N° INSTALACAO CEMIG CLASSE SUBCLASSE MODALIDADE TARIFARIA N° DA FATURA
12.105.708.018-45 TRIFASICO COMERCIAL CONVENCIONAL B3 80041432
DETALHAMENTO DA FATURA
ITENS DA FATURA UNIDADE QUANTIDADE TARIFA VALOR (R$)
ENERGIA INJETADA NETZ kWh 3.980,00 R$ 1,12995 R$ 4.497,20
SALDOS ANTERIORES R$ 9,39
TOTAL CLIENTE NETZ R$ 3.067,49
Informacgées Gerais: Vocé economizou nos ultimos 12 meses com a NETZ R$ 1.443,51
0.00 0.00 0.00 —0.00 0.00 0.00 000 000 037 1.84 2.20
= = =
Nov/25 Dez/25 Jan/26 Fev/26 Mar/26 Abr/26 Mai/26 Jun/26 Jul/26 Ago/26 Set/26 Out/26
N° INSTALACAO CEMIG N° FATURA NETZ MES DE REFERENCIA VENCIMENTO VALOR A PAGAR
12.105.708.018-45 80041432 OUT/26 27/11/2026 R$ 3.067,49
ar | rele Pe ot [a Beneficidrio: Consércio Cuicuros, Minduri - Minas Gerais, CNP] 40.784.640/0001-54
_ sein, Ll a 03399.02454 88200.010085 23648.901017 2 1643000306749
"""


def test_deteccao_netz_antes_da_cemig():
    # A fatura NETZ cita "Nº INSTALAÇÃO CEMIG": não pode cair no parser da CEMIG
    assert classificar_netz(TEXTO) and classificar_netz(TEXTO_OCR)
    assert detectar_concessionaria(TEXTO) == "NETZ"
    assert detectar_concessionaria(TEXTO_OCR) == "NETZ"
    cemig = "CEMIG\nReferente a NOV/2026\nEnergia Elétrica | kWh | 50 | 1,16 | 58,12 | 2,50"
    assert not classificar_netz(cemig) and detectar_concessionaria(cemig) == "CEMIG"


def test_fatura_com_texto():
    r = parse_fatura_netz(TEXTO, "Poço Ginasio Sta Rita_1205249501824.pdf")
    assert r["concessionaria"] == "NETZ"
    assert (r["uc"], r["uc_formatada"]) == ("1205249501824", "12.052.495.018-24")
    assert r["unidade"] == "Poço Ginásio Santa Rita"
    assert r["referencia"] == "OUT/2026" and r["ordem_mes"] == "2026-10"
    assert r["vencimento"] == "27/11/2026"
    assert r["kwh_injetado"] == 10180.0
    assert r["valor_total"] == 8406.32
    assert (r["valor_energia"], r["valor_desconto"], r["desconto_pct"], r["tarifa_kwh"]) == (11675.45, 3269.13, 28.0, 1.1469)
    assert r["fatura_netz"] == "80039754"
    assert r["endereco"] == "Rua Vereador Julio Fortes 1 CX"
    assert r["observacao"] == ""
    # como na planilha: só kWh injetado e valor total; o resto em branco
    for k in ("kwh_medido", "kwh_cativo", "valor_cativo", "valor_injetado", "outros_valores", "saldo_geracao"):
        assert r[k] is None, k


def test_fatura_ocr_com_saldos_anteriores_e_sem_linha_de_desconto():
    r = parse_fatura_netz(TEXTO_OCR, "Poço Riacho_1210570801845.pdf")
    assert r["uc"] == "1210570801845" and r["unidade"] == "Poço Riacho"
    assert r["referencia"] == "OUT/2026"  # o gráfico "Out/26" (minúsculas) não interfere
    assert r["kwh_injetado"] == 3980.0 and r["valor_total"] == 3067.49
    assert r["saldos_anteriores"] == 9.39
    # desconto não lido no OCR: calculado pelo total (4497,20 + 9,39 - 3067,49 = 1439,10 = 32%)
    assert r["desconto_calculado"] and r["valor_desconto"] == 1439.10 and r["desconto_pct"] == 32.0
    assert r["observacao"] == "Inclui Saldos Anteriores de R$ 9,39"


def test_erros_de_leitura_viram_observacao():
    # kWh lido errado pelo OCR: kWh x tarifa deixa de fechar com o valor da energia
    r = parse_fatura_netz(TEXTO_OCR.replace("3.980,00", "3.680,00"), "Poço Riacho_1210570801845.pdf")
    assert "kWh x tarifa" in r["observacao"]
    # valor a pagar diferente em um dos campos
    r = parse_fatura_netz(TEXTO.replace("VALOR A PAGAR\nR$ 8.406,32\nInformações", "VALOR A PAGAR\nR$ 8.406,82\nInformações"))
    assert "diverge entre os campos" in r["observacao"] and r["valor_total"] == 8406.32
    # nome do arquivo com UC diferente da do PDF (acontece: Caixa Redonda)
    r = parse_fatura_netz(TEXTO, "EEAT Caixa Redonda_6641728010815.pdf")
    assert r["uc"] == "1205249501824" and "UC do arquivo (6641728010815) difere" in r["observacao"]
    # sem nada reconhecível
    r = parse_fatura_netz("NETZ ENERGIA INJETADA NETZ", "x.pdf")
    assert "Valor total não identificado" in r["observacao"] and r["valor_total"] is None


def test_planilha_netz():
    import openpyxl
    from rg.planilha import gerar_planilha_excel

    r = parse_fatura_netz(TEXTO, "Poço Ginasio Sta Rita_1205249501824.pdf")
    ws = openpyxl.load_workbook(io.BytesIO(gerar_planilha_excel([r]))).active
    linha = {ws.cell(1, c).value: ws.cell(2, c).value for c in range(1, 17)}
    assert linha["Concessionária"] == "NETZ" and linha["UC"] == "12.052.495.018-24"
    assert linha["Energia Injetada / GD (kWh)"] == 10180.0 and linha["Valor Total Fatura (R$)"] == 8406.32
    for col in ("Consumo Medido (kWh)", "Consumo Cativo (kWh)", "Valor Cativo / Disp. (R$)", "Valor GD Líquido (R$)", "CIP / Outros (R$)"):
        assert linha[col] is None, col


def test_pdf_ilegivel_nao_inventa_valores():
    r = registro_pdf_ilegivel("Poço Riacho_1210570801845.pdf")
    assert r["uc"] == "1210570801845" and r["unidade"] == "Poço Riacho"
    assert r["valor_total"] is None and r["kwh_injetado"] is None and "OCR indisponível" in r["observacao"]


def test_pdfs_reais_e_zip():
    r = processar_arquivo_pdf(open(PDF_COM_TEXTO, "rb").read(), "Poço Ginasio Sta Rita_1205249501824.pdf")
    assert (r["concessionaria"], r["valor_total"], r["kwh_injetado"], r["observacao"]) == ("NETZ", 8406.32, 10180.0, "")
    if not shutil.which("tesseract"):
        print("  (OCR pulado: Tesseract não instalado)")
        return
    r = processar_arquivo_pdf(open(PDF_SEM_TEXTO, "rb").read(), "Poço Riacho_1210570801845.pdf")
    assert (r["concessionaria"], r["uc"], r["referencia"]) == ("NETZ", "1210570801845", "OUT/2026")
    assert (r["valor_total"], r["kwh_injetado"], r["saldos_anteriores"]) == (3067.49, 3980.0, 9.39)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(PDF_COM_TEXTO, "Poço Ginasio Sta Rita_1205249501824.pdf")
        zf.write(PDF_SEM_TEXTO, "Poço Riacho_1210570801845.pdf")
    buf.name = "Netz.zip"
    buf.seek(0)
    regs = processar_uploads([buf])
    assert sorted(x["valor_total"] for x in regs) == [3067.49, 8406.32]


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_"):
            fn()
    print("OK - Todos os testes do parser NETZ passaram.")
