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

## Etapa 3: sentimento, tema e tentativas de previsão (pronta)

`sentimento.py` dá a cada notícia uma nota de **-1** (ruim para o preço) a
**+1** (boa), usando listas de palavras em português e inglês, e marca os
temas (regulação, segurança, tecnologia/IA, institucional, macro, exchange,
mercado). As listas ficam no topo do arquivo e podem ser ajustadas.
Teste rápido: `python sentimento.py "Bitcoin despenca após hack em exchange"`.

`previsao.py` faz, a cada hora cheia, uma **tentativa de previsão** para BTC e
ETH: junta o sentimento das notícias das últimas 6 horas (as mais novas
pesam mais) e registra "alta", "queda" ou "estavel" para daqui a 1h, 4h e
24h, com o preço do momento. Quando o prazo vence, confere com o preço real.

## Como rodar o teste de uma semana

```bash
pip install -r requirements.txt
python radar.py rodar          # deixe rodando (servidor na nuvem ou computador ligado)
```

Isso coleta preços a cada minuto, notícias a cada 5 minutos, registra
previsões a cada hora e confere as vencidas. A qualquer momento (ou no fim
da semana):

```bash
python radar.py relatorio
```

O relatório mostra, por moeda e prazo, o acerto do radar e uma
**referência ingênua** (chutar sempre o resultado mais comum). O radar só
mostra sinal de verdade se ganhar dessa referência com folga. Ele também
mostra a variação média do preço quando o radar previu alta e quando previu
queda.

Em uma semana são cerca de 168 previsões por moeda e prazo (só 7 rodadas
independentes no prazo de 24h), então o resultado ainda pode ser sorte.

Para manter rodando num servidor Linux mesmo depois de sair do terminal:

```bash
nohup python radar.py rodar > radar.log 2>&1 &
```

## Próximas etapas

4. **Análise**: depois da semana, ver quais temas e fontes realmente antecipavam
   movimento e ajustar pesos e listas de palavras (ou trocar a classificação por um
   modelo de linguagem).
5. **Alertas**: avisar quando aparecer algo relevante.

> O sistema organiza informação e mede padrões do passado; não garante
> previsão de ganhos.
