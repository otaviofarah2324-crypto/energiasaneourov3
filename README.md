# Controle de Energia — SANEOURO (`Controle_Energia`)

Aplicação Streamlit para leitura automatizada de faturas de energia (CEMIG Grupo B e Grupo A com HP/HFP e OCR, NETZ, Sou Vagalume/COMERC e ALUPAR/ACE) e preenchimento fiel da aba `Controle_Energia` em `rg energia.xlsx`.

## Estrutura do Projeto

- `app.py`: Interface web Streamlit (upload da planilha modelo + PDFs/ZIPs, conferência tabular e download do `.xlsx` atualizado).
- `rg/config.py`: Mapeamento oficial de UCs atuais (12/13 dígitos) e antigas (`30...`) para `SNO_...` e modalidades tarifárias de Alta Tensão.
- `rg/extract.py`: Extração de texto e OCR automático (`pypdf` -> `pdfplumber` -> `pypdfium2` + `pytesseract`), identificação de Grupo B/A (Verde/Azul) e separação de Consumo HP (`AC`) e HFP (`AD`).
- `rg/netz.py`: Classificação e extração de faturas NETZ / COMERC (`Injeção de energia renovável (compra)`).
- `rg/alupar.py`: Classificação e extração de faturas ALUPAR / ACE (`Mercado Livre Incentivado`).
- `rg/planilha.py`: Atualização *in-place* pela chave `(Mês, Unidade SNO_, Distribuidora)` e clonagem de bloco-modelo com ajuste de fórmulas e estilos para meses novos.

## Comandos Git para atualizar o repositório

```bash
git status
git add .
git commit -m "feat: suporte a Alta Tensao HP/HFP com OCR e preenchimento in-place Controle_Energia"
git push
```
