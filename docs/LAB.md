# Lab: agente que sobrevive a uma queda

## 1. Previsão (antes de rodar)

O processo morre em vários pontos de uma investigação e é religado.

| # | pergunta | meu palpite | por quê |
|---|---|---|---|
| 1 | Só com o estado salvo pelo LangGraph, em que porcentagem dos pontos o resultado final sai igual? | | |
| 2 | Qual ação sai duplicada: abrir ticket, pôr em quarentena ou as duas? | | |
| 3 | Com o ledger, sobra algum ponto que dá errado? | | |

## 2. Mão na massa

| ordem | função | arquivo | teste |
|---|---|---|---|
| 1 | `run_once` | `src/incident_agent/warehouse.py` | `uv run pytest tests/test_warehouse.py` |
| 2 | `approval_covers` | `src/incident_agent/agent.py` | `uv run pytest tests/test_agent.py` |

## 3. Experimento

`uv run python -m evaluation.crashes`. Os pontos com resultado diferente ficam em
`evaluation/results/crashes.json`.

## 4. Previsão x realidade

| # | palpite | real | o que eu não tinha considerado |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |

## 5. Explique com suas palavras

- Por que gravar o ledger antes ou depois do efeito, fora da transação, não resolve?
- Por que a aprovação precisa citar a ação exata?
