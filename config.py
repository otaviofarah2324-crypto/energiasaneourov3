"""Configurações de concessionárias, meses e mapeamento de UCs SANEOURO."""

# Rótulo da concessionária nas faturas do mercado livre (ALUP / ACE Comercializadora)
CONCESSIONARIA_ALUPAR = "ALUPAR / ACE"

# Rótulo da comercializadora/geradora das faturas de energia injetada (GD por assinatura)
CONCESSIONARIA_NETZ = "NETZ"

MESES_PT = {
    1: "JAN", 2: "FEV", 3: "MAR", 4: "ABR",
    5: "MAI", 6: "JUN", 7: "JUL", 8: "AGO",
    9: "SET", 10: "OUT", 11: "NOV", 12: "DEZ",
}

MESES_NUM = {
    "JAN": 1, "JANEIRO": 1,
    "FEV": 2, "FEVEREIRO": 2,
    "MAR": 3, "MARÇO": 3, "MARCO": 3,
    "ABR": 4, "ABRIL": 4,
    "MAI": 5, "MAIO": 5,
    "JUN": 6, "JUNHO": 6,
    "JUL": 7, "JULHO": 7,
    "AGO": 8, "AGOSTO": 8,
    "SET": 9, "SETEMBRO": 9,
    "OUT": 10, "OUTUBRO": 10,
    "NOV": 11, "NOVEMBRO": 11,
    "DEZ": 12, "DEZEMBRO": 12,
}

# Mapeamento conhecido de UCs / instalações antigas -> Nome padronizado da unidade
UC_PARA_UNIDADE = {
    "1266531501810": "Caixa 4 - Água Limpa",
    "664174601800": "Poço Engenho II",
    "1240014401890": "Poço Jabuticabas",
    "1339929201842": "EEE Jardim Esperança",
    "664463701827": "Reservatório Dionísio",
    "664485101894": "Sistema Produtor Miguel Burnier",
    "757969801885": "EEAT Marambaia",
    "1254275701878": "EPAR",
    "664465801886": "ETA Funil",
    "3007370164": "ETA Funil",
    # Instalações CEMIG das faturas NETZ (nomes iguais aos da planilha de controle, sem o prefixo SNO_)
    "1007401101889": "Bomba Dom Bosco",
    "667682401807": "Booster Tombadouro",
    "748029601844": "Centro Operacional",
    "664172801815": "EEAT Caixa Redonda",
    "1175873201846": "EEAT Canil São Sebastião",
    "664164101872": "EEAT da Lapa",
    "664172601834": "EEAT Maria Coelho",
    "664486901802": "EEAT Vila Alegre",
    "664168801838": "EEAT Vila São José",
    "812798101830": "EEE São Sebastião",
    "988075001891": "ETE Parque da Lagoa",
    "690338901856": "ETE São Bartolomeu",
    "757844401806": "ETA Ant. Pereira - Distribuição",
    "607173301839": "Sede/Loja Bauxita 3",
    "607173401824": "Sede/Loja Bauxita 4",
    "890870401827": "Poço Campestre",
    "664467401888": "Poço Coelhos",
    "670090001833": "Poço do Campo",
    "664177001803": "Poço Dom Veloso",
    "664483501892": "Poço Eng. Correia",
    "757847601820": "Poço Eng. Correia II",
    "1205249501824": "Poço Ginásio Santa Rita",
    "1210570801845": "Poço Riacho",
    "664484101802": "Sistema Produtor - Glaura",
    "664174501802": "Sistema Produtor - Lavras Novas",
    "664465101848": "Sistema Produtor - Rodrigo Silva",
    "664485401860": "Sistema Produtor - Soares",
}
