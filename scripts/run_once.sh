#!/usr/bin/env bash
# Executa uma rodada completa do experimento:
#   1. sobe broker, assinante e publicador
#   2. coleta CPU e memória do broker em paralelo
#   3. espera o assinante terminar
#   4. encerra a coleta, derruba os contêineres e mostra um resumo
#
# Uso (a partir de qualquer pasta):
#   ~/tcc-mqtt/scripts/run_once.sh piloto01
#
# Os arquivos saem em data/raw/<RUN_ID>_pub.csv, _sub.csv e _res.csv

set -euo pipefail

RUN_ID="${1:-teste}"
export RUN_ID

cd "$(dirname "$0")/.."            # raiz do projeto
PY="$PWD/.venv/bin/python"          # Python do ambiente virtual do projeto

if [ -e "data/raw/${RUN_ID}_sub.csv" ]; then
  echo "Já existem dados para RUN_ID=${RUN_ID}. Use outro nome." >&2
  exit 1
fi

COLLECTOR_PID=""

stop_collector() {
  # SIGTERM em vez de SIGINT: processos em segundo plano de scripts bash
  # ignoram SIGINT. Se em 10 s o coletor não sair, força o encerramento.
  if [ -n "$COLLECTOR_PID" ] && kill -0 "$COLLECTOR_PID" 2>/dev/null; then
    kill -TERM "$COLLECTOR_PID" 2>/dev/null || true
    for _ in $(seq 20); do
      kill -0 "$COLLECTOR_PID" 2>/dev/null || break
      sleep 0.5
    done
    kill -KILL "$COLLECTOR_PID" 2>/dev/null || true
  fi
  COLLECTOR_PID=""
}

cleanup() {
  stop_collector
  docker compose down > /dev/null 2>&1 || true
}
# Se o script for interrompido (Ctrl+C) ou falhar, não deixa nada rodando
trap 'echo; echo "Interrompido: encerrando coletor e contêineres..."; cleanup; exit 130' INT TERM

docker compose up -d --build

"$PY" monitor/collect_stats.py --container broker --out "data/raw/${RUN_ID}_res.csv" &
COLLECTOR_PID=$!

echo "Aguardando o assinante terminar (cerca de 45 s)..."
docker compose wait subscriber > /dev/null

stop_collector

docker compose logs publisher subscriber
docker compose down

"$PY" analysis/quick_check.py "data/raw/${RUN_ID}"
