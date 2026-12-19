"""Testes offline do monitor de notícias (não acessam a internet)."""

from datetime import datetime, timezone

import requests

import monitor_noticias as mn


def ms_utc(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp() * 1000)

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Exemplo</title>
<item>
  <title>Bitcoin cai 5% ap&#243;s temor com computa&#231;&#227;o qu&#226;ntica</title>
  <link>https://exemplo.com/btc-cai</link>
  <description><![CDATA[<p>Investidores vendem <b>BTC</b> e Ether.</p>]]></description>
  <pubDate>Sat, 19 Dec 2026 18:30:00 +0000</pubDate>
</item>
<item>
  <title>Regula&#231;&#227;o de exchanges avan&#231;a no Congresso</title>
  <link>https://exemplo.com/regulacao</link>
  <description>Sem moedas citadas. Ethernet n&#227;o conta.</description>
  <pubDate>Sat, 19 Dec 2026 17:00:00 -0300</pubDate>
</item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Exemplo Atom</title>
<entry>
  <title>Solana bate recorde de transa&#231;&#245;es</title>
  <link rel="alternate" href="https://exemplo.com/sol"/>
  <summary>Rede da Solana processa volume in&#233;dito.</summary>
  <published>2026-12-19T19:00:00Z</published>
</entry>
</feed>"""


def test_le_rss_limpa_html_e_detecta_moedas():
    noticias = mn.ler_feed("Exemplo", RSS)
    assert len(noticias) == 2
    btc = noticias[0]
    assert btc.titulo == "Bitcoin cai 5% após temor com computação quântica"
    assert btc.resumo == "Investidores vendem BTC e Ether."
    assert btc.moedas == ["BTC", "ETH"]
    assert btc.publicado_ms == ms_utc(2026, 12, 19, 18, 30)
    # "Ethernet" não pode ser confundido com Ethereum
    assert noticias[1].moedas == []
    assert noticias[1].publicado_ms == ms_utc(2026, 12, 19, 20, 0)  # 17:00 -03:00


def test_le_atom():
    (sol,) = mn.ler_feed("Atom", ATOM)
    assert sol.link == "https://exemplo.com/sol"
    assert sol.moedas == ["SOL"]
    assert sol.publicado_ms == ms_utc(2026, 12, 19, 19, 0)


def test_nao_duplica_noticias():
    conn = mn.abrir_banco(":memory:")
    noticias = mn.ler_feed("Exemplo", RSS)
    assert mn.salvar_noticias(conn, noticias, 1) == 2
    assert mn.salvar_noticias(conn, noticias, 2) == 0
    moedas = conn.execute(
        "SELECT moedas FROM noticias ORDER BY publicado_ms DESC"
    ).fetchall()
    assert moedas == [("",), ("BTC,ETH",)]


class SessaoFalsa:
    def __init__(self, respostas):
        self.respostas = respostas
        self.headers = {}

    def get(self, url, timeout):
        resposta = self.respostas[url]
        if isinstance(resposta, Exception):
            raise resposta
        return RespostaFalsa(resposta)


class RespostaFalsa:
    def __init__(self, conteudo):
        self.content = conteudo

    def raise_for_status(self):
        pass


def test_uma_fonte_com_erro_nao_derruba_as_outras():
    conn = mn.abrir_banco(":memory:")
    sessao = SessaoFalsa({
        "http://a": RSS,
        "http://b": requests.ConnectionError("fora do ar"),
        "http://c": b"isto nao e xml",
        "http://d": ATOM,
    })
    fontes = {"A": "http://a", "B": "http://b", "C": "http://c", "D": "http://d"}
    assert mn.coletar_todas(conn, fontes, sessao) == 3
