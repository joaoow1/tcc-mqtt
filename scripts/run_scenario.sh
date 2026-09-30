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
#
# Garantias:
#   - começa derrubando qualquer resto de execução anterior;
#   - ao sair por qualquer motivo (sucesso, falha, Ctrl+C), para o coletor e
#     derruba os contêineres (trap EXIT);
#   - se o publicador ou o assinante falhar, mostra os logs dos três
#     contêineres, move os CSVs da execução para data/raw/falhas/ e sai com 1.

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

if ls "data/raw/${RUN_ID}_"*.csv > /dev/null 2>&1; then
  echo "Já existem dados para RUN_ID=${RUN_ID}. Use outro nome." >&2
  exit 1
fi

# Pré-requisitos dos cenários com TLS e com autenticação
if [ "$USE_TLS" = "1" ] && [ ! -r certs/server.key ]; then
  echo "Faltam certificados legíveis em certs/. Rode scripts/gen_certs.sh." >&2
  exit 1
fi
if [ "$USE_AUTH" = "1" ] && [ ! -r broker/config/passwd ]; then
  echo "broker/config/passwd ausente ou ilegível para $(id -un) (ver seção 7.4)." >&2
  exit 1
fi

COLLECTOR_PID=""
stop_collector() {
  # SIGTERM em vez de SIGINT: processos em segundo plano de scripts bash
  # ignoram SIGINT. Se em 10 s o coletor não sair, força o encerramento.
  if [ -n "$COLLECTOR_PID" ] && kill -0 "$COLLECTOR_PID" 2>/dev/null; then
    kill -TERM "$COLLECTOR_PID" 2>/dev/null || true
    for _ in $(seq 20); do kill -0 "$COLLECTOR_PID" 2>/dev/null || break; sleep 0.5; done
    kill -KILL "$COLLECTOR_PID" 2>/dev/null || true
  fi
  COLLECTOR_PID=""
}
cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  stop_collector
  docker compose down --remove-orphans > /dev/null 2>&1 || true
  exit "$rc"
}
trap cleanup EXIT
trap 'echo; echo "Interrompido: limpando..."; exit 130' INT TERM

fail() {
  echo
  echo "---------- logs (broker, publisher, subscriber) ----------"
  docker compose logs broker publisher subscriber || true
  mkdir -p data/raw/falhas
  mv -f "data/raw/${RUN_ID}_"*.csv data/raw/falhas/ 2>/dev/null || true
  echo
  echo "FALHA: $1" >&2
  echo "CSVs desta execução (se houver) movidos para data/raw/falhas/." >&2
  exit 1
}

# limpeza de restos de execuções anteriores
docker compose down --remove-orphans > /dev/null 2>&1 || true

echo "== Cenário ${SCENARIO} (CONF=${CONF_DIR}, porta ${PORT}, TLS=${USE_TLS}, AUTH=${USE_AUTH}) =="
docker compose up -d --build

"$PY" monitor/collect_stats.py --container broker --out "data/raw/${RUN_ID}_res.csv" &
COLLECTOR_PID=$!

echo "Aguardando o assinante terminar (cerca de 45 s)..."
# `docker wait` devolve o código de saída mesmo se o contêiner já tiver
# terminado (ao contrário de `docker compose wait`).
SUB_RC=$(docker wait subscriber 2>/dev/null || echo 99)
PUB_RC=$(docker wait publisher 2>/dev/null || echo 99)

stop_collector

if [ "$SUB_RC" != "0" ] || [ "$PUB_RC" != "0" ]; then
  fail "assinante saiu com código ${SUB_RC}; publicador com código ${PUB_RC}."
fi

docker compose logs broker publisher subscriber
docker compose down --remove-orphans > /dev/null 2>&1 || true
"$PY" analysis/quick_check.py "data/raw/${RUN_ID}"
