"""Testes offline do coletor (não acessam a internet)."""

import sqlite3

import coletor_precos as cp

MIN = cp.MINUTO_MS


def candle(abertura_ms: int, preco: float) -> list:
    return [
        abertura_ms, str(preco), str(preco + 1), str(preco - 1), str(preco),
        "2.5", abertura_ms + MIN - 1, "250000.0", 42, "1", "100", "0",
    ]


class SessaoFalsa:
    """Imita a API: devolve candles a partir de startTime até 'agora'."""

    def __init__(self, agora_ms: int, limite: int = cp.LIMITE_POR_PEDIDO):
        self.agora_ms = agora_ms
        self.limite = limite
        self.pedidos = 0

    def get(self, url, params, timeout):
        self.pedidos += 1
        inicio = params["startTime"] // MIN * MIN
        dados = []
        t = inicio
        while t <= self.agora_ms and len(dados) < self.limite:
            dados.append(candle(t, 100.0 + t / MIN % 10))
            t += MIN
        return RespostaFalsa(dados)


class RespostaFalsa:
    def __init__(self, dados):
        self.dados = dados

    def raise_for_status(self):
        pass

    def json(self):
        return self.dados


def _banco() -> sqlite3.Connection:
    return cp.abrir_banco(":memory:")


def test_primeira_coleta_busca_historico_e_ignora_candle_aberto():
    conn = _banco()
    agora_ms = 1_700_000_000_000 + 30_000  # meio de um minuto
    sessao = SessaoFalsa(agora_ms)
    n = cp.coletar_simbolo(conn, sessao, "BTCUSDT", dias_historico=1 / 24,
                           relogio=lambda: agora_ms / 1000)
    # 1 hora de histórico = 60 candles fechados (o candle atual, aberto, fica de fora)
    assert n == 60
    ultimo = cp.ultimo_candle_ms(conn, "BTCUSDT")
    assert ultimo + MIN <= agora_ms


def test_coleta_incremental_nao_duplica_e_pagina():
    conn = _banco()
    agora_ms = 1_700_000_000_000
    sessao = SessaoFalsa(agora_ms, limite=100)
    n1 = cp.coletar_simbolo(conn, sessao, "ETHUSDT", dias_historico=1 / 4,
                            relogio=lambda: agora_ms / 1000)
    assert n1 == 360  # 6 horas, em várias páginas de 100
    assert sessao.pedidos >= 4

    depois_ms = agora_ms + 5 * MIN
    sessao.agora_ms = depois_ms
    n2 = cp.coletar_simbolo(conn, sessao, "ETHUSDT", dias_historico=1 / 4,
                            relogio=lambda: depois_ms / 1000)
    assert n2 == 5
    total = conn.execute("SELECT COUNT(*) FROM precos").fetchone()[0]
    assert total == 365
