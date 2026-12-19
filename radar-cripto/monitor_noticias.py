"""Monitor de notícias de criptomoedas (Radar de Criptomoedas).

Lê os feeds RSS/Atom de sites de notícias de cripto, identifica quais moedas
cada notícia cita e guarda tudo no mesmo banco SQLite dos preços, para depois
comparar notícias com os movimentos de preço.

Uso:
    python monitor_noticias.py              # lê os feeds uma vez e sai
    python monitor_noticias.py --loop       # fica lendo a cada 5 minutos
    python monitor_noticias.py --intervalo 120 --loop
"""

from __future__ import annotations

import argparse
import hashlib
import html
import logging
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

BANCO_PADRAO = Path(__file__).with_name("dados") / "radar.db"

# Fontes de notícias (nome -> URL do feed). Edite à vontade.
FONTES = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/.rss/full/",
    "The Block": "https://www.theblock.co/rss.xml",
    "Cointelegraph Brasil": "https://br.cointelegraph.com/rss",
    "Livecoins": "https://livecoins.com.br/feed/",
    "Portal do Bitcoin": "https://portaldobitcoin.uol.com.br/feed/",
}

# Moeda -> termos que indicam que a notícia fala dela.
MOEDAS = {
    "BTC": ["bitcoin", "btc"],
    "ETH": ["ethereum", "ether", "eth"],
    "SOL": ["solana"],
    "XRP": ["xrp", "ripple"],
    "BNB": ["bnb", "binance coin"],
    "ADA": ["cardano"],
    "DOGE": ["dogecoin", "doge"],
    "USDT": ["tether", "usdt"],
    "USDC": ["usdc"],
}
_PADROES_MOEDAS = {
    simbolo: re.compile(r"\b(" + "|".join(map(re.escape, termos)) + r")\b", re.I)
    for simbolo, termos in MOEDAS.items()
}

ATOM = "{http://www.w3.org/2005/Atom}"
log = logging.getLogger("noticias")


@dataclass
class Noticia:
    fonte: str
    titulo: str
    resumo: str
    link: str
    publicado_ms: int | None

    @property
    def id(self) -> str:
        chave = self.link or f"{self.fonte}|{self.titulo}"
        return hashlib.sha1(chave.encode()).hexdigest()

    @property
    def moedas(self) -> list[str]:
        texto = f"{self.titulo} {self.resumo}"
        return [s for s, p in _PADROES_MOEDAS.items() if p.search(texto)]


def abrir_banco(caminho: Path | str) -> sqlite3.Connection:
    if str(caminho) != ":memory:":
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(caminho)
    criar_tabela_noticias(conn)
    return conn


def criar_tabela_noticias(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS noticias (
            id           TEXT PRIMARY KEY,   -- hash do link
            fonte        TEXT NOT NULL,
            titulo       TEXT NOT NULL,
            resumo       TEXT NOT NULL,
            link         TEXT NOT NULL,
            publicado_ms INTEGER,            -- data de publicação (epoch ms, UTC)
            coletado_ms  INTEGER NOT NULL,   -- quando o monitor viu a notícia
            moedas       TEXT NOT NULL       -- ex.: "BTC,ETH" (vazio = geral)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_noticias_publicado ON noticias(publicado_ms)"
    )


def _texto_limpo(valor: str | None) -> str:
    if not valor:
        return ""
    sem_tags = re.sub(r"<[^>]+>", " ", valor)
    return re.sub(r"\s+", " ", html.unescape(sem_tags)).strip()


def _data_ms(valor: str | None) -> int | None:
    if not valor:
        return None
    valor = valor.strip()
    try:
        data = parsedate_to_datetime(valor)  # formato RSS: "Sat, 19 Dec 2026 20:00:00 +0000"
    except (TypeError, ValueError):
        try:
            data = datetime.fromisoformat(valor.replace("Z", "+00:00"))  # formato Atom
        except ValueError:
            return None
    if data.tzinfo is None:
        data = data.replace(tzinfo=timezone.utc)
    return int(data.timestamp() * 1000)


def ler_feed(fonte: str, xml_texto: bytes | str) -> list[Noticia]:
    """Interpreta um feed RSS 2.0 ou Atom e devolve as notícias."""
    raiz = ET.fromstring(xml_texto)
    noticias = []

    for item in raiz.iter("item"):  # RSS
        noticias.append(
            Noticia(
                fonte=fonte,
                titulo=_texto_limpo(item.findtext("title")),
                resumo=_texto_limpo(item.findtext("description"))[:1000],
                link=(item.findtext("link") or "").strip(),
                publicado_ms=_data_ms(item.findtext("pubDate")),
            )
        )

    for entry in raiz.iter(f"{ATOM}entry"):  # Atom
        link_el = entry.find(f"{ATOM}link[@rel='alternate']")
        if link_el is None:
            link_el = entry.find(f"{ATOM}link")
        noticias.append(
            Noticia(
                fonte=fonte,
                titulo=_texto_limpo(entry.findtext(f"{ATOM}title")),
                resumo=_texto_limpo(
                    entry.findtext(f"{ATOM}summary")
                    or entry.findtext(f"{ATOM}content")
                )[:1000],
                link=(link_el.get("href", "") if link_el is not None else "").strip(),
                publicado_ms=_data_ms(
                    entry.findtext(f"{ATOM}published")
                    or entry.findtext(f"{ATOM}updated")
                ),
            )
        )

    return [n for n in noticias if n.titulo]


def salvar_noticias(
    conn: sqlite3.Connection, noticias: list[Noticia], agora_ms: int
) -> int:
    """Grava só notícias ainda não vistas. Retorna quantas eram novas."""
    antes = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO noticias VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                n.id, n.fonte, n.titulo, n.resumo, n.link,
                n.publicado_ms, agora_ms, ",".join(n.moedas),
            )
            for n in noticias
        ],
    )
    conn.commit()
    return conn.total_changes - antes


def coletar_todas(
    conn: sqlite3.Connection, fontes: dict[str, str], sessao=None
) -> int:
    total = 0
    sessao = sessao or requests.Session()
    sessao.headers.setdefault("User-Agent", "radar-cripto/1.0 (leitor de RSS)")
    for fonte, url in fontes.items():
        try:
            resp = sessao.get(url, timeout=20)
            resp.raise_for_status()
            noticias = ler_feed(fonte, resp.content)
        except (requests.RequestException, ET.ParseError) as erro:
            log.warning("%s: falha ao ler o feed (%s)", fonte, erro)
            continue
        novas = salvar_noticias(conn, noticias, int(time.time() * 1000))
        total += novas
        log.info("%s: %d notícias no feed, %d novas", fonte, len(noticias), novas)
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor de notícias de cripto")
    parser.add_argument("--banco", type=Path, default=BANCO_PADRAO)
    parser.add_argument("--loop", action="store_true", help="ler os feeds sem parar")
    parser.add_argument(
        "--intervalo", type=int, default=300, help="segundos entre leituras no loop"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    conn = abrir_banco(args.banco)
    try:
        with requests.Session() as sessao:
            while True:
                novas = coletar_todas(conn, FONTES, sessao)
                log.info("Total de notícias novas nesta rodada: %d", novas)
                if not args.loop:
                    break
                time.sleep(args.intervalo)
    except KeyboardInterrupt:
        log.info("Encerrado.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
