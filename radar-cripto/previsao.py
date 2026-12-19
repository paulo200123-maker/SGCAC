"""Tentativas de previsão e avaliação (Radar de Criptomoedas).

A cada rodada, para cada moeda, o sistema olha o sentimento das notícias
recentes e registra uma tentativa de previsão: "alta", "queda" ou "estavel"
para os próximos 1h, 4h e 24h, junto com o preço daquele momento.
Quando o prazo vence, compara com o preço real e marca se acertou.

O relatório compara o acerto com uma referência ingênua (chutar sempre o
resultado mais comum). Só vale a pena levar a previsão a sério se ela
ganhar dessa referência por uma margem razoável e com muitas amostras.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass

MOEDAS_PREVISAO = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
HORIZONTES_H = [1, 4, 24]
JANELA_NOTICIAS_H = 6       # notícias das últimas 6 horas contam
PESO_NOTICIA_GERAL = 0.3    # notícia sem moeda citada pesa menos que uma sobre a moeda
LIMIAR_SINAL = 0.15         # sentimento médio acima disso -> "alta"; abaixo do negativo -> "queda"
MIN_NOTICIAS = 3            # com menos notícias que isso, a previsão é "estavel"
# Variação de preço abaixo disso conta como "estavel" no resultado real.
BANDA_ESTAVEL = {1: 0.003, 4: 0.006, 24: 0.015}

HORA_MS = 3_600_000
TOLERANCIA_PRECO_MS = 5 * 60_000  # aceita um preço com até 5 min de diferença


def criar_tabela_previsoes(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS previsoes (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            criado_ms      INTEGER NOT NULL,
            moeda          TEXT    NOT NULL,
            horizonte_h    INTEGER NOT NULL,
            previsto       TEXT    NOT NULL,  -- alta / queda / estavel
            sinal          REAL    NOT NULL,  -- sentimento médio ponderado
            n_noticias     INTEGER NOT NULL,
            preco_inicial  REAL    NOT NULL,
            preco_final    REAL,              -- preenchido quando o prazo vence
            variacao       REAL,              -- (final / inicial) - 1
            real           TEXT,              -- alta / queda / estavel
            acertou        INTEGER,           -- 1 ou 0
            UNIQUE (criado_ms, moeda, horizonte_h)
        )
        """
    )
    conn.commit()


def preco_em(conn: sqlite3.Connection, simbolo: str, momento_ms: int) -> float | None:
    """Preço de fechamento do último minuto fechado até o momento dado."""
    linha = conn.execute(
        """
        SELECT abertura_ms, fechamento FROM precos
        WHERE simbolo = ? AND abertura_ms <= ?
        ORDER BY abertura_ms DESC LIMIT 1
        """,
        (simbolo, momento_ms),
    ).fetchone()
    if linha is None or momento_ms - linha[0] > TOLERANCIA_PRECO_MS:
        return None
    return linha[1]


@dataclass
class Sinal:
    valor: float
    n_noticias: int


def sinal_noticias(conn: sqlite3.Connection, moeda: str, agora_ms: int) -> Sinal:
    """Média ponderada do sentimento das notícias recentes.

    Notícias mais novas pesam mais (decaimento exponencial), e notícias gerais
    (sem moeda citada) pesam menos que as que citam a moeda.
    """
    inicio = agora_ms - JANELA_NOTICIAS_H * HORA_MS
    linhas = conn.execute(
        """
        SELECT COALESCE(publicado_ms, coletado_ms) AS quando, sentimento, moedas
        FROM noticias
        WHERE sentimento IS NOT NULL
          AND COALESCE(publicado_ms, coletado_ms) BETWEEN ? AND ?
        """,
        (inicio, agora_ms),
    ).fetchall()

    soma = soma_pesos = 0.0
    n = 0
    for quando, sentimento, moedas in linhas:
        lista = [m for m in moedas.split(",") if m]
        if moeda in lista:
            peso = 1.0
        elif not lista:
            peso = PESO_NOTICIA_GERAL
        else:
            continue  # notícia sobre outra moeda
        idade_h = (agora_ms - quando) / HORA_MS
        peso *= math.exp(-idade_h / JANELA_NOTICIAS_H)
        soma += peso * sentimento
        soma_pesos += peso
        n += 1
    return Sinal(round(soma / soma_pesos, 4) if soma_pesos else 0.0, n)


def direcao_prevista(sinal: Sinal) -> str:
    if sinal.n_noticias < MIN_NOTICIAS:
        return "estavel"
    if sinal.valor > LIMIAR_SINAL:
        return "alta"
    if sinal.valor < -LIMIAR_SINAL:
        return "queda"
    return "estavel"


def direcao_real(variacao: float, horizonte_h: int) -> str:
    banda = BANDA_ESTAVEL.get(horizonte_h, 0.005)
    if variacao > banda:
        return "alta"
    if variacao < -banda:
        return "queda"
    return "estavel"


def registrar_previsoes(conn: sqlite3.Connection, agora_ms: int) -> int:
    """Registra uma tentativa de previsão por moeda e horizonte."""
    criadas = 0
    for moeda, simbolo in MOEDAS_PREVISAO.items():
        preco = preco_em(conn, simbolo, agora_ms)
        if preco is None:
            continue  # sem preço recente, não dá para avaliar depois
        sinal = sinal_noticias(conn, moeda, agora_ms)
        previsto = direcao_prevista(sinal)
        for horizonte in HORIZONTES_H:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO previsoes
                    (criado_ms, moeda, horizonte_h, previsto, sinal, n_noticias, preco_inicial)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (agora_ms, moeda, horizonte, previsto, sinal.valor, sinal.n_noticias, preco),
            )
            criadas += cur.rowcount
    conn.commit()
    return criadas


def avaliar_vencidas(conn: sqlite3.Connection, agora_ms: int) -> int:
    """Confere as previsões cujo prazo já venceu. Retorna quantas foram avaliadas."""
    pendentes = conn.execute(
        """
        SELECT id, criado_ms, moeda, horizonte_h, previsto, preco_inicial
        FROM previsoes
        WHERE acertou IS NULL AND criado_ms + horizonte_h * ? <= ?
        """,
        (HORA_MS, agora_ms),
    ).fetchall()
    avaliadas = 0
    for id_, criado, moeda, horizonte, previsto, inicial in pendentes:
        final = preco_em(conn, MOEDAS_PREVISAO[moeda], criado + horizonte * HORA_MS)
        if final is None:
            continue  # falta o preço daquele momento; tenta de novo depois
        variacao = final / inicial - 1
        real = direcao_real(variacao, horizonte)
        conn.execute(
            """
            UPDATE previsoes SET preco_final = ?, variacao = ?, real = ?, acertou = ?
            WHERE id = ?
            """,
            (final, variacao, real, int(real == previsto), id_),
        )
        avaliadas += 1
    conn.commit()
    return avaliadas


def relatorio(conn: sqlite3.Connection) -> str:
    """Texto com o desempenho das previsões já avaliadas."""
    linhas_saida = ["RELATÓRIO DO RADAR DE CRIPTOMOEDAS", ""]
    total = conn.execute("SELECT COUNT(*) FROM previsoes").fetchone()[0]
    avaliadas = conn.execute(
        "SELECT COUNT(*) FROM previsoes WHERE acertou IS NOT NULL"
    ).fetchone()[0]
    linhas_saida.append(f"Previsões registradas: {total} (avaliadas: {avaliadas})")
    if not avaliadas:
        linhas_saida.append("Ainda não há previsões com prazo vencido.")
        return "\n".join(linhas_saida)

    for moeda in MOEDAS_PREVISAO:
        for horizonte in HORIZONTES_H:
            dados = conn.execute(
                """
                SELECT previsto, real, acertou, variacao FROM previsoes
                WHERE moeda = ? AND horizonte_h = ? AND acertou IS NOT NULL
                """,
                (moeda, horizonte),
            ).fetchall()
            if not dados:
                continue
            n = len(dados)
            acertos = sum(d[2] for d in dados)
            reais = [d[1] for d in dados]
            mais_comum = max(set(reais), key=reais.count)
            referencia = reais.count(mais_comum) / n

            linhas_saida.append("")
            linhas_saida.append(f"{moeda} em {horizonte}h  ({n} previsões)")
            linhas_saida.append(f"  Acerto do radar:        {acertos / n:6.1%}")
            linhas_saida.append(
                f"  Referência ingênua:     {referencia:6.1%}  (chutar sempre '{mais_comum}')"
            )
            for direcao in ("alta", "queda", "estavel"):
                sub = [d for d in dados if d[0] == direcao]
                if sub:
                    media = sum(d[3] for d in sub) / len(sub)
                    taxa = sum(d[2] for d in sub) / len(sub)
                    linhas_saida.append(
                        f"  Quando previu {direcao:<8} {len(sub):4d}x  "
                        f"acertou {taxa:6.1%}  variação média {media:+.2%}"
                    )

    linhas_saida += [
        "",
        "Como ler: o radar só mostra sinal de verdade se o acerto ficar bem acima",
        "da referência ingênua, e se, quando prevê 'alta', a variação média for",
        "positiva (e negativa quando prevê 'queda'). Com poucas previsões, a",
        "diferença pode ser só sorte.",
    ]
    return "\n".join(linhas_saida)
