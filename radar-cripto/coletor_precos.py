"""Coletor de preços de criptomoedas (Radar de Criptomoedas).

Baixa candles de 1 minuto da API pública de dados de mercado da Binance
e guarda num banco SQLite. Não precisa de chave de API.

Uso:
    python coletor_precos.py            # coleta uma vez e sai
    python coletor_precos.py --loop     # fica rodando, coletando a cada minuto
    python coletor_precos.py --dias 7   # na primeira coleta, busca 7 dias de histórico
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from pathlib import Path

import requests

# Endpoint público só de dados de mercado (não exige conta nem chave).
API_BASE = "https://data-api.binance.vision"
SIMBOLOS_PADRAO = ["BTCUSDT", "ETHUSDT"]
INTERVALO = "1m"
MINUTO_MS = 60_000
LIMITE_POR_PEDIDO = 1000  # máximo aceito pela Binance

BANCO_PADRAO = Path(__file__).with_name("dados") / "radar.db"

log = logging.getLogger("coletor")


def abrir_banco(caminho: Path | str) -> sqlite3.Connection:
    if str(caminho) != ":memory:":
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(caminho)
    criar_tabela_precos(conn)
    return conn


def criar_tabela_precos(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS precos (
            simbolo     TEXT    NOT NULL,
            abertura_ms INTEGER NOT NULL,  -- início do candle (epoch em ms, UTC)
            abertura    REAL    NOT NULL,
            maxima      REAL    NOT NULL,
            minima      REAL    NOT NULL,
            fechamento  REAL    NOT NULL,
            volume      REAL    NOT NULL,  -- volume na moeda (ex.: BTC)
            volume_usdt REAL    NOT NULL,  -- volume em USDT
            negocios    INTEGER NOT NULL,
            PRIMARY KEY (simbolo, abertura_ms)
        )
        """
    )


def ultimo_candle_ms(conn: sqlite3.Connection, simbolo: str) -> int | None:
    linha = conn.execute(
        "SELECT MAX(abertura_ms) FROM precos WHERE simbolo = ?", (simbolo,)
    ).fetchone()
    return linha[0]


def buscar_candles(
    sessao: requests.Session, simbolo: str, inicio_ms: int, api_base: str = API_BASE
) -> list[list]:
    resp = sessao.get(
        f"{api_base}/api/v3/klines",
        params={
            "symbol": simbolo,
            "interval": INTERVALO,
            "startTime": inicio_ms,
            "limit": LIMITE_POR_PEDIDO,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def salvar_candles(
    conn: sqlite3.Connection, simbolo: str, candles: list[list], agora_ms: int
) -> int:
    """Grava só candles já fechados. Retorna quantos foram gravados."""
    linhas = [
        (
            simbolo,
            int(c[0]),
            float(c[1]),
            float(c[2]),
            float(c[3]),
            float(c[4]),
            float(c[5]),
            float(c[7]),
            int(c[8]),
        )
        for c in candles
        if int(c[6]) < agora_ms  # c[6] = horário de fechamento do candle
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO precos VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", linhas
    )
    conn.commit()
    return len(linhas)


def coletar_simbolo(
    conn: sqlite3.Connection,
    sessao: requests.Session,
    simbolo: str,
    dias_historico: float,
    api_base: str = API_BASE,
    relogio=time.time,
) -> int:
    agora_ms = int(relogio() * 1000)
    ultimo = ultimo_candle_ms(conn, simbolo)
    if ultimo is None:
        inicio = agora_ms - int(dias_historico * 24 * 60 * MINUTO_MS)
    else:
        inicio = ultimo + MINUTO_MS

    total = 0
    while inicio < agora_ms - MINUTO_MS:
        candles = buscar_candles(sessao, simbolo, inicio, api_base)
        if not candles:
            break
        total += salvar_candles(conn, simbolo, candles, agora_ms)
        proximo = int(candles[-1][0]) + MINUTO_MS
        if proximo <= inicio:
            break
        inicio = proximo
    return total


def coletar_todos(
    conn: sqlite3.Connection,
    simbolos: list[str],
    dias_historico: float,
    api_base: str = API_BASE,
) -> None:
    with requests.Session() as sessao:
        for simbolo in simbolos:
            try:
                n = coletar_simbolo(conn, sessao, simbolo, dias_historico, api_base)
                log.info("%s: %d candles novos", simbolo, n)
            except requests.RequestException as erro:
                log.warning("%s: falha ao coletar (%s)", simbolo, erro)


def main() -> None:
    parser = argparse.ArgumentParser(description="Coletor de preços de cripto")
    parser.add_argument("--simbolos", nargs="+", default=SIMBOLOS_PADRAO)
    parser.add_argument("--banco", type=Path, default=BANCO_PADRAO)
    parser.add_argument(
        "--dias", type=float, default=1, help="histórico na primeira coleta"
    )
    parser.add_argument("--loop", action="store_true", help="coletar a cada minuto")
    parser.add_argument("--api", default=API_BASE, help="URL base da API")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    conn = abrir_banco(args.banco)
    try:
        while True:
            coletar_todos(conn, args.simbolos, args.dias, args.api)
            if not args.loop:
                break
            # Espera até alguns segundos depois da virada do próximo minuto.
            time.sleep(60 - time.time() % 60 + 2)
    except KeyboardInterrupt:
        log.info("Encerrado.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
