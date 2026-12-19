# Radar de Criptomoedas

Sistema para analisar criptomoedas (começando por Bitcoin e Ethereum),
ligando notícias aos movimentos de preço.

## Etapa 1: coletor de preços (pronta)

`coletor_precos.py` baixa candles de 1 minuto da API pública de dados de
mercado da Binance (`data-api.binance.vision`, sem chave de API) e guarda
num banco SQLite em `dados/precos.db`.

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

## Próximas etapas

2. **Monitor de notícias**: coletar manchetes (RSS de sites de cripto) com data e hora.
3. **Sentimento e tema**: classificar cada notícia (positiva/negativa, assunto).
4. **Análise**: comparar notícias com o que o preço fez nas horas seguintes,
   usando o histórico, para ver que tipo de notícia realmente antecipava movimento.
5. **Alertas**: avisar quando aparecer algo relevante.

> O sistema organiza informação e mede padrões do passado; não garante
> previsão de ganhos.
