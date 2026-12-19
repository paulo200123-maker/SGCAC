"""Classificação de sentimento e tema das notícias (Radar de Criptomoedas).

Usa uma lista de palavras em português e inglês: cada termo positivo soma,
cada termo negativo subtrai. O resultado fica entre -1 (muito negativo para o
preço) e +1 (muito positivo). É simples e transparente de propósito: dá para
ver por que cada notícia recebeu a nota, e ajustar as listas abaixo.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

# Termos que costumam indicar notícia boa para o preço. Peso padrão 1.
# Um "*" no fim aceita variações (ex.: "dispar*" pega dispara, disparou).
POSITIVOS = {
    # português
    "alta": 1, "sobe": 1, "subiu": 1, "dispar*": 1.5, "valoriz*": 1,
    "recorde": 1.5, "máxima histórica": 2, "ganho*": 1, "lucro*": 1,
    "aprova*": 1.5, "adoção": 1, "otimis*": 1, "compra*": 0.5, "acumula*": 0.5,
    "entrada*": 0.5, "rali": 1.5, "recupera*": 1, "parceria*": 1,
    # inglês
    "surge*": 1.5, "soar*": 1.5, "rall*": 1.5, "gain*": 1, "rise*": 1, "rising": 1,
    "jump*": 1, "climb*": 1, "record high": 2, "all-time high": 2, "ath": 1.5,
    "bull*": 1, "approv*": 1.5, "adoption": 1, "inflow*": 1, "upgrade*": 0.5,
    "partnership*": 1, "recover*": 1, "optimis*": 1, "buy*": 0.5, "accumulat*": 0.5,
}

# Termos que costumam indicar notícia ruim para o preço.
NEGATIVOS = {
    # português
    "queda": 1, "cai": 1, "caiu": 1, "despenc*": 1.5, "desvaloriz*": 1,
    "perda*": 1, "prejuízo*": 1, "baixa": 0.5, "hack*": 2, "ataque*": 1.5,
    "roubo*": 2, "golpe*": 2, "fraude*": 2, "falência": 2, "colapso": 2,
    "proib*": 1.5, "banimento": 1.5, "processo*": 1, "investiga*": 1,
    "medo": 1, "pânico": 1.5, "venda*": 0.5, "saída*": 0.5, "liquida*": 1,
    "vulnerab*": 1.5, "ameaça*": 1, "crise": 1.5, "pessimis*": 1, "pane": 1.5,
    "instabilidade": 1,
    # inglês
    "drop*": 1, "fall*": 1, "fell": 1, "plung*": 1.5, "crash*": 2, "tumbl*": 1.5,
    "slump*": 1.5, "sink*": 1, "loss*": 1, "bear*": 1, "hacked": 2, "exploit*": 2,
    "stolen": 2, "theft": 2, "scam*": 2, "fraud*": 2, "bankrupt*": 2, "collapse*": 2,
    "ban": 1.5, "bans": 1.5, "banned": 1.5, "lawsuit*": 1, "sue*": 1, "probe*": 1,
    "fear*": 1, "panic*": 1.5, "sell-off": 1.5, "selloff": 1.5, "outflow*": 1,
    "liquidat*": 1, "vulnerab*": 1.5, "threat*": 1, "crisis": 1.5, "outage*": 1.5,
}

# Tema -> termos. Uma notícia pode ter mais de um tema.
TEMAS = {
    "regulacao": ["regula*", "sec", "cvm", "lei", "leis", "law*", "congress*", "congresso",
                  "senado", "senate", "governo", "government", "imposto*", "tax*",
                  "proib*", "ban", "banned"],
    "seguranca": ["hack*", "exploit*", "roubo*", "stolen", "theft", "golpe*", "scam*",
                  "fraude*", "fraud*", "vulnerab*", "ataque*", "attack*"],
    "tecnologia_ia": ["quântic*", "quantum", "inteligência artificial", "ia", "ai",
                      "upgrade*", "fork", "rede", "network", "layer"],
    "institucional": ["etf*", "blackrock", "fidelity", "institucion*", "institutional",
                      "fundo*", "fund*", "treasury", "tesouraria", "microstrategy",
                      "strategy", "banco*", "bank*"],
    "macro": ["fed", "juros", "interest rate*", "rate cut*", "inflação", "inflation",
              "cpi", "dólar", "dollar", "recessão", "recession", "tarifa*", "tariff*"],
    "exchange": ["exchange*", "corretora*", "binance", "coinbase", "kraken", "okx",
                 "bybit", "listagem", "listing*", "delist*"],
    "mercado": ["preço", "price*", "mercado", "market*", "trader*", "liquida*",
                "liquidat*", "volume"],
}


def _compilar(termo: str) -> re.Pattern:
    if termo.endswith("*"):
        return re.compile(r"\b" + re.escape(termo[:-1]) + r"\w*", re.I)
    return re.compile(r"\b" + re.escape(termo) + r"\b", re.I)


_POS = [(_compilar(t), p) for t, p in POSITIVOS.items()]
_NEG = [(_compilar(t), p) for t, p in NEGATIVOS.items()]
_TEMAS = {tema: [_compilar(t) for t in termos] for tema, termos in TEMAS.items()}


@dataclass
class Classificacao:
    sentimento: float  # -1 a +1
    temas: list[str]
    positivos: list[str]
    negativos: list[str]


def classificar(titulo: str, resumo: str = "") -> Classificacao:
    """O título pesa o dobro do resumo, porque resume melhor a notícia."""
    pontos_pos = pontos_neg = 0.0
    achados_pos: list[str] = []
    achados_neg: list[str] = []
    for texto, peso_texto in ((titulo, 2.0), (resumo, 1.0)):
        for padrao, peso in _POS:
            for m in padrao.finditer(texto):
                pontos_pos += peso * peso_texto
                achados_pos.append(m.group(0).lower())
        for padrao, peso in _NEG:
            for m in padrao.finditer(texto):
                pontos_neg += peso * peso_texto
                achados_neg.append(m.group(0).lower())

    total = pontos_pos + pontos_neg
    # O "+ 2" amortece notícias com um único termo, para não darem nota extrema.
    sentimento = (pontos_pos - pontos_neg) / (total + 2) if total else 0.0

    texto_todo = f"{titulo} {resumo}"
    temas = [t for t, padroes in _TEMAS.items() if any(p.search(texto_todo) for p in padroes)]
    return Classificacao(round(sentimento, 3), temas, achados_pos, achados_neg)


def preparar_colunas(conn: sqlite3.Connection) -> None:
    """Acrescenta as colunas de classificação à tabela de notícias, se faltarem."""
    existentes = {linha[1] for linha in conn.execute("PRAGMA table_info(noticias)")}
    if "sentimento" not in existentes:
        conn.execute("ALTER TABLE noticias ADD COLUMN sentimento REAL")
    if "temas" not in existentes:
        conn.execute("ALTER TABLE noticias ADD COLUMN temas TEXT")
    conn.commit()


def classificar_pendentes(conn: sqlite3.Connection, refazer: bool = False) -> int:
    """Classifica as notícias ainda sem nota. Retorna quantas foram classificadas."""
    preparar_colunas(conn)
    filtro = "" if refazer else "WHERE sentimento IS NULL"
    linhas = conn.execute(f"SELECT id, titulo, resumo FROM noticias {filtro}").fetchall()
    atualizacoes = []
    for id_, titulo, resumo in linhas:
        c = classificar(titulo, resumo)
        atualizacoes.append((c.sentimento, ",".join(c.temas), id_))
    conn.executemany(
        "UPDATE noticias SET sentimento = ?, temas = ? WHERE id = ?", atualizacoes
    )
    conn.commit()
    return len(atualizacoes)


if __name__ == "__main__":
    import sys

    frase = " ".join(sys.argv[1:]) or "Bitcoin despenca após hack em exchange"
    print(classificar(frase))
