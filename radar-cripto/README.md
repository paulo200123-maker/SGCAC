# Radar de Criptomoedas

Sistema para analisar criptomoedas (começando por Bitcoin e Ethereum),
ligando notícias aos movimentos de preço.

## Etapa 1: coletor de preços (pronta)

`coletor_precos.py` baixa candles de 1 minuto da API pública de dados de
mercado da Binance (`data-api.binance.vision`, sem chave de API) e guarda
num banco SQLite em `dados/radar.db`.

```bash
pip install -r requirements.txt

# coleta uma vez (na primeira vez, busca 1 dia de histórico)
python coletor_precos.py

# busca 30 dias de histórico na primeira vez
python coletor_precos.py --dias 30

# fica rodando e coleta a cada minuto (para deixar na nuvem)
python coletor_precos.py --loop

# outras moedas
python coletor_precos.py --simbolos BTCUSDT ETHUSDT SOLUSDT
```

Tabela `precos`: `simbolo`, `abertura_ms` (início do minuto, UTC),
`abertura`, `maxima`, `minima`, `fechamento`, `volume`, `volume_usdt`,
`negocios`. Só grava minutos já fechados e não duplica ao rodar de novo.

Testes (não acessam a internet): `python -m pytest`

## Etapa 2: monitor de notícias (pronta)

`monitor_noticias.py` lê os feeds RSS/Atom de sites de cripto (CoinDesk,
Cointelegraph, Decrypt, Bitcoin Magazine, The Block, Cointelegraph Brasil,
Livecoins, Portal do Bitcoin), identifica as moedas citadas em cada notícia
(BTC, ETH, SOL, XRP...) e grava no mesmo banco `dados/radar.db`.

```bash
# lê os feeds uma vez
python monitor_noticias.py

# fica lendo a cada 5 minutos (para deixar na nuvem)
python monitor_noticias.py --loop

# a cada 2 minutos
python monitor_noticias.py --loop --intervalo 120
```

Tabela `noticias`: `fonte`, `titulo`, `resumo`, `link`, `publicado_ms`
(data de publicação, UTC), `coletado_ms` (quando o monitor viu), `moedas`
(ex.: `BTC,ETH`; vazio = notícia geral). Não duplica notícias.
As fontes e as moedas ficam nos dicionários `FONTES` e `MOEDAS` no topo do arquivo.

Exemplo de consulta:

```sql
SELECT datetime(publicado_ms/1000, 'unixepoch') AS quando, fonte, titulo
FROM noticias WHERE moedas LIKE '%BTC%' ORDER BY publicado_ms DESC LIMIT 20;
```

## Próximas etapas

3. **Sentimento e tema**: classificar cada notícia (positiva/negativa, assunto).
4. **Análise**: comparar notícias com o que o preço fez nas horas seguintes,
   usando o histórico, para ver que tipo de notícia realmente antecipava movimento.
5. **Alertas**: avisar quando aparecer algo relevante.

> O sistema organiza informação e mede padrões do passado; não garante
> previsão de ganhos.
