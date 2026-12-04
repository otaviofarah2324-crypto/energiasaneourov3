# Controle de Energia — SANEOURO (`Controle_Energia`)

Aplicação Streamlit para leitura automatizada de faturas de energia (CEMIG Grupo B e Grupo A com HP/HFP e OCR, NETZ, Sou Vagalume/COMERC e ALUPAR/ACE) e preenchimento fiel da aba `Controle_Energia` em `rg energia.xlsx`.

## Estrutura do Projeto

- `app.py`: Interface web Streamlit. Fluxo: enviar a planilha modelo e as faturas (PDF/ZIP) → clicar em **▶️ Iniciar análise** (nada é lido antes do clique) → conferir/editar a tabela → baixar o `.xlsx` atualizado. Se os arquivos enviados mudarem depois da análise, o app avisa para analisar de novo.
- `rg/config.py`: Mapeamento oficial de UCs atuais (12/13 dígitos) e antigas (`30...`) para `SNO_...` e modalidades tarifárias de Alta Tensão.
- `rg/extract.py`: Extração de texto e OCR automático (`pypdf` -> `pdfplumber` -> `pypdfium2` + `pytesseract`), identificação de Grupo B/A (Verde/Azul) e separação de Consumo HP (`AC`) e HFP (`AD`).
- `rg/netz.py`: Classificação e extração de faturas NETZ / COMERC (`Injeção de energia renovável (compra)`).
- `rg/alupar.py`: Faturas ALUPAR / ACE (`Mercado Livre Incentivado`). **Uma pasta do ZIP = um registro**: junta `Fatura.pdf` + `Relatório.pdf` + `NF.xml` (o `DANFE.pdf` é reconhecido e descartado). Regras: só o **valor total** é preenchido (consumo e demais valores ficam vazios; os kWh/HP/HFP vêm da fatura CEMIG correspondente); o **mês de referência vem do Relatório**; vencimento e endereço vêm da NF.xml; a unidade vem de `UC_PARA_UNIDADE`. Divergências entre os arquivos vão para a coluna `observacao`.
- `rg/planilha.py`: Atualização *in-place* pela chave `(Mês, Unidade SNO_, Distribuidora)` e clonagem de bloco-modelo com ajuste de fórmulas e estilos para meses novos.

## Testes

```bash
pip install pytest
python -m pytest -q          # ou: PYTHONPATH=. python tests/test_alupar.py
```

`tests/test_alupar.py` cobre os parsers, o ZIP de 9 pastas (9 registros, não 27), nomes com acento corrompido, PDFs soltos e a gravação na planilha (corrigindo no lugar uma linha já existente).

## Comandos Git para atualizar o repositório

```bash
git status
git add .
git commit -m "feat: suporte a Alta Tensao HP/HFP com OCR e preenchimento in-place Controle_Energia"
git push
```
