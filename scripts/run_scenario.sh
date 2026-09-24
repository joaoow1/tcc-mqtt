#!/usr/bin/env bash
# Executa uma rodada em um cenário de segurança específico.
#
# Uso:
#   scripts/run_scenario.sh <cenario> <RUN_ID>
# onde <cenario> é um de: s1 s2 s3 s4
#
# Exemplos:
#   scripts/run_scenario.sh s1 piloto_s1_01
#   scripts/run_scenario.sh s4 piloto_s4_01

set -euo pipefail

SCENARIO="${1:-s1}"
RUN_ID="${2:-teste}"

case "$SCENARIO" in
  s1) export CONF_DIR=s1-sem-seguranca PORT=1883 USE_TLS=0 USE_AUTH=0 ;;
  s2) export CONF_DIR=s2-auth          PORT=1883 USE_TLS=0 USE_AUTH=1 ;;
  s3) export CONF_DIR=s3-tls           PORT=8883 USE_TLS=1 USE_AUTH=0 ;;
  s4) export CONF_DIR=s4-auth-tls      PORT=8883 USE_TLS=1 USE_AUTH=1 ;;
  *) echo "Cenário inválido: $SCENARIO (use s1, s2, s3 ou s4)" >&2; exit 1 ;;
esac
export RUN_ID PORT

cd "$(dirname "$0")/.."
PY="$PWD/.venv/bin/python"

if [ -e "data/raw/${RUN_ID}_sub.csv" ]; then
  echo "Já existem dados para RUN_ID=${RUN_ID}. Use outro nome." >&2
  exit 1
fi

COLLECTOR_PID=""
stop_collector() {
  if [ -n "$COLLECTOR_PID" ] && kill -0 "$COLLECTOR_PID" 2>/dev/null; then
    kill -TERM "$COLLECTOR_PID" 2>/dev/null || true
    for _ in $(seq 20); do kill -0 "$COLLECTOR_PID" 2>/dev/null || break; sleep 0.5; done
    kill -KILL "$COLLECTOR_PID" 2>/dev/null || true
  fi
  COLLECTOR_PID=""
}
cleanup() { stop_collector; docker compose down > /dev/null 2>&1 || true; }
trap 'echo; echo "Interrompido: limpando..."; cleanup; exit 130' INT TERM

echo "== Cenário ${SCENARIO} (CONF=${CONF_DIR}, porta ${PORT}, TLS=${USE_TLS}, AUTH=${USE_AUTH}) =="
docker compose up -d --build

"$PY" monitor/collect_stats.py --container broker --out "data/raw/${RUN_ID}_res.csv" &
COLLECTOR_PID=$!

echo "Aguardando o assinante terminar (cerca de 45 s)..."
docker compose wait subscriber > /dev/null

stop_collector
docker compose logs publisher subscriber
docker compose down
"$PY" analysis/quick_check.py "data/raw/${RUN_ID}"
