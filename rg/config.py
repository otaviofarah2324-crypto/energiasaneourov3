import re
from typing import Dict, Optional
"""Configurações de concessionárias, meses, mapeamento SNO_ e perfis tarifários SANEOURO."""

CONCESSIONARIA_ALUPAR = "ACE"
CONCESSIONARIA_NETZ = "NETZ"

MESES_PT = {
    1: "JAN", 2: "FEV", 3: "MAR", 4: "ABR",
    5: "MAI", 6: "JUN", 7: "JUL", 8: "AGO",
    9: "SET", 10: "OUT", 11: "NOV", 12: "DEZ",
}

MESES_PLANILHA = {
    1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
    5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
    9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro",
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

# Mapeamento UC (atual 12/13 dígitos + antiga 30...) -> Nome exato da coluna C em Controle_Energia
UC_PARA_UNIDADE = {
    # --- Baixa Tensão / Média Tensão (UCs atuais 12/13 dígitos) ---
    "1007401101889": "SNO_Bomba Dom Bosco",
    "667682401807": "SNO_Booster Tombadouro",
    "748029601844": "SNO_Centro Operacional",
    "664172801815": "SNO_EEAT Caixa Redonda",
    "1175873201846": "SNO_EEAT Canil São Sebastião",
    "664164101872": "SNO_EEAT da Lapa",
    "757969801885": "SNO_EEAT Marambaia",
    "664172601834": "SNO_EEAT Maria Coelho",
    "721497601875": "SNO_EEAT Proj. Sorria",
    "664486901802": "SNO_EEAT Vila Alegre",
    "664168801838": "SNO_EEAT Vila São José",
    "812798101830": "SNO_EEE São Sebastião",
    "1254275701878": "SNO_ETE EPAR Osso de Boi",
    "757844401806": "SNO_ETA Ant. Pereira - Distribuição",
    "702496601850": "SNO_ETA Funil -  EEAB+Produção",
    "664465801886": "SNO_ETA Funil - ADM",
    "702505301802": "SNO_ETA Itacolomi",
    "797401101810": "SNO_ETA Jardim Botânico",
    "988075001891": "SNO_ETE Parque da Lagoa",
    "690338901856": "SNO_ETE São Bartolomeu",
    "1231011601830": "SNO_Poço Água Limpa",
    "1266531501810": "SNO_Poço Água Limpa",
    "890870401827": "SNO_Poço Campestre",
    "664467401888": "SNO_Poço Coelhos",
    "670090001833": "SNO_Poço do Campo",
    "664177001803": "SNO_Poço Dom Veloso",
    "664483501892": "SNO_Poço Eng. Correia",
    "757847601820": "SNO_Poço Eng. Correia II",
    "664174601800": "SNO_Poço Engenho II",
    "1205249501824": "SNO_Poço Ginásio Santa Rita",
    "1309147301872": "SNO_Poço Gouveia",
    "1153909201898": "SNO_Poço II Antônio Pereira",
    "1240014401890": "SNO_Poço Jabuticaba",
    "780288101815": "SNO_Poço Maciel",
    "1210570801845": "SNO_Poço Riacho",
    "664463701827": "SNO_Reserv. Dionísio",
    "607173301839": "SNO_Sede/Loja Bauxita 3",
    "607173401824": "SNO_Sede/Loja Bauxita 4",
    "798372401871": "SNO_Sistema Produtor - Caixa 3",
    "664484101802": "SNO_Sistema Produtor - Glaura",
    "664174501802": "SNO_Sistema Produtor - Lavras Novas",
    "664485101894": "SNO_Sistema Produtor - Miguel Burnier",
    "664465101848": "SNO_Sistema Produtor - Rodrigo Silva",
    "664465101849": "SNO_Sistema Produtor - Rodrigo Silva",
    "664485401860": "SNO_Sistema Produtor - Soares",
    # --- UCs antigas (30... - Contratos / Alupar / ACE / CEMIG) ---
    "3006606474": "SNO_Sede/Loja Bauxita 3",
    "3006606476": "SNO_Sede/Loja Bauxita 4",
    "3013056422": "SNO_Bomba Dom Bosco",
    "3007408920": "SNO_Booster Tombadouro",
    "3010454637": "SNO_Centro Operacional",
    "3007366345": "SNO_EEAT Caixa Redonda",
    "3014748561": "SNO_EEAT Canil São Sebastião",
    "3007366257": "SNO_EEAT da Lapa",
    "3015193409": "SNO_EEAT E Res. Caixa 600",
    "3010554403": "SNO_EEAT Marambaia",
    "3007366343": "SNO_EEAT Maria Coelho",
    "3007366301": "SNO_EEAT Piedade",
    "3010188903": "SNO_EEAT Proj. Sorria",
    "3007370387": "SNO_EEAT Vila Alegre",
    "3007366305": "SNO_EEAT Vila São José",
    "3011104961": "SNO_EEE São Sebastião",
    "3011623150": "SNO_ETA Amarantina",
    "3010553120": "SNO_ETA Ant. Pereira - Distribuição",
    "3009020983": "SNO_ETA Funil -  EEAB+Produção",
    "3007370164": "SNO_ETA Funil - ADM",
    "3009021071": "SNO_ETA Itacolomi",
    "3010950470": "SNO_ETA Jardim Botânico",
    "3012861348": "SNO_ETE Parque da Lagoa",
    "3007662332": "SNO_ETE São Bartolomeu",
    "3015305470": "SNO_Poço Água Limpa",
    "3011887258": "SNO_Poço Campestre",
    "3007370180": "SNO_Poço Coelhos",
    "3007437983": "SNO_Poço do Campo",
    "3007366388": "SNO_Poço Dom Veloso",
    "3007370353": "SNO_Poço Eng. Correia",
    "3010553152": "SNO_Poço Eng. Correia II",
    "3007366363": "SNO_Poço Engenho II",
    "3015044807": "SNO_Poço Ginásio Santa Rita",
    "3014527844": "SNO_Poço II Antônio Pereira",
    "3015395833": "SNO_Poço Jabuticaba",
    "3010778656": "SNO_Poço Maciel",
    "3015098303": "SNO_Poço Riacho",
    "3007370143": "SNO_Reserv. Dionísio",
    "3010960217": "SNO_Sistema Produtor - Caixa 3",
    "3007370359": "SNO_Sistema Produtor - Glaura",
    "3007366362": "SNO_Sistema Produtor - Lavras Novas",
    "3007370369": "SNO_Sistema Produtor - Miguel Burnier",
    "3007370157": "SNO_Sistema Produtor - Rodrigo Silva",
    "3007370372": "SNO_Sistema Produtor - Soares",
}

# Unidades de Alta Tensão (Grupo A) e suas modalidades na CEMIG e na ACE
UNIDADES_ALTA_TENSAO = {
    "SNO_EEAT E Res. Caixa 600": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Verde"},
    "SNO_EEAT Proj. Sorria": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Verde"},
    "SNO_ETA Amarantina": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Verde"},
    "SNO_ETA Funil -  EEAB+Produção": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Azul"},
    "SNO_ETA Itacolomi": {"cemig_tarifa": "Alta Tensão_Azul", "ace_tarifa": "Alta Tensão_Azul"},
    "SNO_ETA Jardim Botânico": {"cemig_tarifa": "Alta Tensão_Azul", "ace_tarifa": "Alta Tensão_Verde"},
    "SNO_Poço Água Limpa": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Verde"},
    "SNO_Poço II Antônio Pereira": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Verde"},
    "SNO_Sistema Produtor - Caixa 3": {"cemig_tarifa": "Alta Tensão_Verde", "ace_tarifa": "Alta Tensão_Verde"},
}


ALIASES_UNIDADE: Dict[str, str] = {
    "reservatorio dionisio": "SNO_Reserv. Dionísio",
    "reserv dionisio": "SNO_Reserv. Dionísio",
    "dionisio": "SNO_Reserv. Dionísio",
    "caixa 600": "SNO_EEAT E Res. Caixa 600",
    "res caixa 600": "SNO_EEAT E Res. Caixa 600",
    "reserv caixa 600": "SNO_EEAT E Res. Caixa 600",
    "reservatorio caixa 600": "SNO_EEAT E Res. Caixa 600",
    "eeat caixa 600": "SNO_EEAT E Res. Caixa 600",
    "eeat res caixa 600": "SNO_EEAT E Res. Caixa 600",
    "eeat e res caixa 600": "SNO_EEAT E Res. Caixa 600",
}


def _chave_normalizada_unidade(texto: str) -> str:
    import unicodedata

    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", str(texto or ""))
        if unicodedata.category(c) != "Mn"
    ).lower()
    sem_prefixo = re.sub(r"^sno[_\-\s]*", "", sem_acento)
    sem_pont = re.sub(r"[^a-z0-9]+", " ", sem_prefixo).strip()
    return sem_pont


def normalizar_nome_unidade(candidato: str) -> Optional[str]:
    """Converte nomes de arquivo/pasta/alias para o nome oficial SNO_... da planilha."""
    chave = _chave_normalizada_unidade(candidato)
    if not chave:
        return None

    if chave in ALIASES_UNIDADE:
        return ALIASES_UNIDADE[chave]

    chave_expandida = re.sub(r"\breserv\b", "reservatorio", chave)
    if chave_expandida in ALIASES_UNIDADE:
        return ALIASES_UNIDADE[chave_expandida]

    for nome_sno in set(UC_PARA_UNIDADE.values()):
        limpo = _chave_normalizada_unidade(nome_sno)
        if chave == limpo or chave in limpo or limpo in chave:
            return nome_sno
        limpo_expandido = re.sub(r"\breserv\b", "reservatorio", limpo)
        if (
            chave_expandida == limpo_expandido
            or chave_expandida in limpo_expandido
            or limpo_expandido in chave_expandida
        ):
            return nome_sno

    return None
