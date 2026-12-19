"""Radar de Criptomoedas: roda tudo junto e gera o relatório.

    python radar.py rodar        # deixa rodando (ex.: uma semana na nuvem)
    python radar.py relatorio    # mostra quanto as previsões acertaram

Ao rodar, a cada minuto coleta os preços; a cada 5 minutos lê as notícias e
classifica as novas; a cada hora cheia registra as tentativas de previsão; e
sempre confere as previsões cujo prazo já venceu.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from pathlib import Path

import requests

import coletor_precos
import monitor_noticias
import previsao
import sentimento

BANCO_PADRAO = Path(__file__).with_name("dados") / "radar.db"
log = logging.getLogger("radar")


def abrir(caminho: Path | str) -> sqlite3.Connection:
    conn = coletor_precos.abrir_banco(caminho)
    monitor_noticias.criar_tabela_noticias(conn)
    sentimento.preparar_colunas(conn)
    previsao.criar_tabela_previsoes(conn)
    return conn


def rodada(
    conn: sqlite3.Connection,
    sessao: requests.Session,
    agora: float,
    ultima_noticia: float,
    ultima_previsao_h: int | None,
    intervalo_noticias: int,
    dias_historico: float,
) -> tuple[float, int | None]:
    # 1) preços
    coletor_precos.coletar_todos(
        conn, list(previsao.MOEDAS_PREVISAO.values()), dias_historico
    )

    # 2) notícias + classificação
    if agora - ultima_noticia >= intervalo_noticias:
        novas = monitor_noticias.coletar_todas(conn, monitor_noticias.FONTES, sessao)
        classificadas = sentimento.classificar_pendentes(conn)
        log.info("Notícias novas: %d, classificadas: %d", novas, classificadas)
        ultima_noticia = agora

    agora_ms = int(agora * 1000)

    # 3) tentativa de previsão, uma vez por hora cheia
    hora_atual = agora_ms // previsao.HORA_MS
    if hora_atual != ultima_previsao_h:
        momento = hora_atual * previsao.HORA_MS
        criadas = previsao.registrar_previsoes(conn, momento)
        log.info("Previsões registradas: %d", criadas)
        if criadas:
            ultima_previsao_h = hora_atual

    # 4) conferir previsões vencidas
    avaliadas = previsao.avaliar_vencidas(conn, agora_ms)
    if avaliadas:
        log.info("Previsões avaliadas: %d", avaliadas)
    return ultima_noticia, ultima_previsao_h


def rodar(caminho: Path, intervalo_noticias: int, dias_historico: float) -> None:
    conn = abrir(caminho)
    ultima_noticia = 0.0
    ultima_previsao_h: int | None = None
    try:
        with requests.Session() as sessao:
            while True:
                try:
                    ultima_noticia, ultima_previsao_h = rodada(
                        conn, sessao, time.time(), ultima_noticia,
                        ultima_previsao_h, intervalo_noticias, dias_historico,
                    )
                except Exception:  # noqa: BLE001 - não deixar o radar parar por um erro
                    log.exception("Erro na rodada; tentando de novo no próximo minuto")
                time.sleep(60 - time.time() % 60 + 2)
    except KeyboardInterrupt:
        log.info("Encerrado.")
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Radar de Criptomoedas")
    parser.add_argument("comando", choices=["rodar", "relatorio"])
    parser.add_argument("--banco", type=Path, default=BANCO_PADRAO)
    parser.add_argument(
        "--intervalo-noticias", type=int, default=300, help="segundos entre leituras"
    )
    parser.add_argument(
        "--dias", type=float, default=1, help="histórico de preços na primeira coleta"
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    if args.comando == "rodar":
        rodar(args.banco, args.intervalo_noticias, args.dias)
    else:
        conn = abrir(args.banco)
        print(previsao.relatorio(conn))
        conn.close()


if __name__ == "__main__":
    main()
