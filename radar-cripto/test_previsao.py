"""Testes offline da classificação, das previsões e do relatório."""

import radar
import sentimento as st
import previsao as pv

HORA = pv.HORA_MS
MIN = 60_000
T0 = 1_800_000_000_000 // HORA * HORA  # uma hora cheia qualquer


def test_classifica_positivo_negativo_e_temas():
    ruim = st.classificar("Bitcoin despenca após hack em exchange")
    assert ruim.sentimento < -0.3
    assert "seguranca" in ruim.temas and "exchange" in ruim.temas

    boa = st.classificar("Bitcoin bate recorde com entrada de ETFs da BlackRock")
    assert boa.sentimento > 0.3
    assert "institucional" in boa.temas

    eng = st.classificar("Ethereum price plunges as fears of quantum attack grow")
    assert eng.sentimento < 0
    assert "tecnologia_ia" in eng.temas

    assert st.classificar("Reunião sobre blockchain acontece amanhã").sentimento == 0


def conn_com_dados():
    conn = radar.abrir(":memory:")
    # preço do BTC: 100 em T0, subindo 1 por minuto
    for i in range(-10, 25 * 60):
        t = T0 + i * MIN
        conn.execute(
            "INSERT INTO precos VALUES ('BTCUSDT', ?, 0, 0, 0, ?, 0, 0, 0)",
            (t, 100 + i * 0.001),
        )
    return conn


def noticia(conn, id_, quando, titulo, moedas):
    conn.execute(
        "INSERT INTO noticias (id, fonte, titulo, resumo, link, publicado_ms, coletado_ms, moedas)"
        " VALUES (?, 'teste', ?, '', '', ?, ?, ?)",
        (id_, titulo, quando, quando, moedas),
    )


def test_ciclo_previsao_e_avaliacao():
    conn = conn_com_dados()
    for i, titulo in enumerate([
        "Bitcoin dispara e bate recorde",
        "Bitcoin sobe com aprovação de ETF",
        "BTC rally continues to record high",
    ]):
        noticia(conn, f"b{i}", T0 - (i + 1) * 30 * MIN, titulo, "BTC")
    noticia(conn, "e1", T0 - HORA, "Ethereum despenca após hack", "ETH")  # outra moeda
    noticia(conn, "velha", T0 - 10 * HORA, "Bitcoin despenca", "BTC")     # fora da janela
    assert st.classificar_pendentes(conn) == 5

    sinal = pv.sinal_noticias(conn, "BTC", T0)
    assert sinal.n_noticias == 3 and sinal.valor > pv.LIMIAR_SINAL

    # ETH não tem preço -> só BTC gera previsões (3 horizontes)
    assert pv.registrar_previsoes(conn, T0) == 3
    assert pv.registrar_previsoes(conn, T0) == 0  # não duplica

    # Depois de 2h, só a de 1h venceu
    assert pv.avaliar_vencidas(conn, T0 + 2 * HORA) == 1
    previsto, real, acertou = conn.execute(
        "SELECT previsto, real, acertou FROM previsoes WHERE horizonte_h = 1"
    ).fetchone()
    # preço subiu 0,06% em 1h -> dentro da banda de 0,3% -> "estavel"
    assert (previsto, real, acertou) == ("alta", "estavel", 0)

    # Depois de 25h, todas venceram; em 24h subiu 1,44% (< 1,5%) -> estavel
    assert pv.avaliar_vencidas(conn, T0 + 25 * HORA) == 2
    texto = pv.relatorio(conn)
    assert "BTC em 1h" in texto and "Referência ingênua" in texto


def test_poucas_noticias_preve_estavel():
    conn = conn_com_dados()
    noticia(conn, "x", T0 - MIN, "Bitcoin dispara", "BTC")
    st.classificar_pendentes(conn)
    pv.registrar_previsoes(conn, T0)
    assert {r[0] for r in conn.execute("SELECT previsto FROM previsoes")} == {"estavel"}


def test_relatorio_vazio():
    assert "Ainda não há" in pv.relatorio(radar.abrir(":memory:"))
