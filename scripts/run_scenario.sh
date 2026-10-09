#!/usr/bin/env bash
# Executa uma rodada em um cenário de segurança e numa condição de carga.
#
# Uso:
#   scripts/run_scenario.sh <cenario> <RUN_ID> [condicao]
#   <cenario>  : s1 s2 s3 s4
#   [condicao] : C0 (padrão). C1 e C2 entram com o gerador de flood.
#
# Exemplos:
#   scripts/run_scenario.sh s1 piloto_s1_04
#   F0_S=3 F1_S=3 F2_S=5 F3_S=5 F4_S=5 scripts/run_scenario.sh s1 dev01    # teste curto
#   RATE=50 scripts/run_scenario.sh s1 calib_r50_01                        # outra carga
#
# Linha do tempo (durações em segundos inteiros, por variável de ambiente;
# padrões provisórios do plano de análise v1, seção 3):
#   F0 (F0_S=10) ocioso: só o broker
#   F1 (F1_S=10) warm-up: sobem assinante e publicador; descartada na análise
#   F2 (F2_S=30) linha de base
#   F3 (F3_S=60) ataque (em C0, só a carga legítima)
#   F4 (F4_S=60) pós-ataque
#   o assinante escuta mais DRAIN_S (5) segundos depois do fim de F4
#
# O script calcula a linha do tempo uma vez, no início de F1, e passa aos
# clientes instantes absolutos no relógio do host (o mesmo time.time_ns() dos
# contêineres). Os instantes de início das fases vão para
# data/raw/<RUN_ID>_phases.csv.
#
# Arquivos por execução, em data/raw/:
#   <RUN_ID>_pub.csv     envios e confirmações (publicador)
#   <RUN_ID>_sub.csv     recebimentos e latência (assinante)
#   <RUN_ID>_res.csv     CPU e memória do broker (API do Docker, ~1 Hz)
#   <RUN_ID>_host.csv    ocupação exata da CPU do host, repouso profundo, CPU de
#                        cada contêiner (cgroup), frequência e temperatura (1 Hz)
#   <RUN_ID>_phases.csv  início de cada fase (ns)
#   <RUN_ID>_meta.json   parâmetros, ambiente, versões, contêineres e situação
#
# Garantias:
#   - começa derrubando qualquer resto de execução anterior;
#   - ao sair por qualquer motivo (sucesso, falha, Ctrl+C), para os coletores e
#     derruba os contêineres (trap EXIT);
#   - em falha ou interrupção, registra a situação no _meta.json, mostra os
#     logs e move os arquivos da execução para data/raw/falhas/.
#   - governor diferente de 'performance', notebook fora da tomada ou energia
#     não fixa geram AVISO, mas não impedem a execução; com STRICT=1 (usado
#     pelos lotes) a execução é recusada antes de começar.
#
# Outras variáveis (a partir de 07/10/2026):
#   BROKER_CPUS, CLIENT_CPUS, ATTACKER_CPUS  fixação de CPUs (cpuset do Docker;
#       padrão: todas). Ex.: BROKER_CPUS=0 CLIENT_CPUS=2 ATTACKER_CPUS=1,3
#   ENERGIA (fixa|padrao, padrão fixa)  o que a prova de energia exige
#   LAT_US (10)  estados de repouso com despertar acima disso são "profundos"
#   STRICT (0|1)  1 = recusa a execução se houver qualquer aviso no início

set -euo pipefail

SCENARIO="${1:-s1}"
RUN_ID="${2:-teste}"
CONDITION="${3:-C0}"

case "$SCENARIO" in
  s1) export CONF_DIR=s1-sem-seguranca PORT=1883 USE_TLS=0 USE_AUTH=0 ;;
  s2) export CONF_DIR=s2-auth          PORT=1883 USE_TLS=0 USE_AUTH=1 ;;
  s3) export CONF_DIR=s3-tls           PORT=8883 USE_TLS=1 USE_AUTH=0 ;;
  s4) export CONF_DIR=s4-auth-tls      PORT=8883 USE_TLS=1 USE_AUTH=1 ;;
  *) echo "Cenário inválido: $SCENARIO (use s1, s2, s3 ou s4)" >&2; exit 1 ;;
esac
case "$CONDITION" in
  C0) FLOOD=0 ;;
  C1) FLOOD=1 FLOOD_MODE=connect ;;
  C2) FLOOD=1 FLOOD_MODE=publish ;;
  *) echo "Condição inválida: $CONDITION (use C0, C1 ou C2)" >&2; exit 1 ;;
esac

# Durações das fases e parâmetros da carga (podem vir do ambiente)
: "${F0_S:=10}" "${F1_S:=10}" "${F2_S:=30}" "${F3_S:=60}" "${F4_S:=60}" "${DRAIN_S:=5}"
: "${RATE:=10}" "${QOS:=1}" "${PAYLOAD_SIZE:=128}" "${START_DELAY:=3}" "${ACK_TIMEOUT:=10}"
: "${FLOOD_RATE:=100}" "${FLOOD_MAX_LIVE:=200}" "${FLOOD_MAX_INFLIGHT:=400}" "${FLOOD_TIMEOUT:=5}" "${FLOOD_PAYLOAD_SIZE:=128}"
ALL_CPUS="0-$(( $(nproc --all) - 1 ))"
: "${BROKER_CPUS:=$ALL_CPUS}" "${CLIENT_CPUS:=$ALL_CPUS}" "${ATTACKER_CPUS:=$ALL_CPUS}"
: "${ENERGIA:=fixa}" "${LAT_US:=10}" "${STRICT:=0}"
for v in BROKER_CPUS CLIENT_CPUS ATTACKER_CPUS; do
  if ! [[ "${!v}" =~ ^[0-9]+([,-][0-9]+)*$ ]]; then
    echo "$v inválido: '${!v}' (formato do Docker, ex.: 0 | 1,3 | 0-3)." >&2; exit 1
  fi
done
case "$ENERGIA" in fixa|padrao) ;; *) echo "ENERGIA inválido: $ENERGIA (fixa|padrao)" >&2; exit 1 ;; esac
for v in F0_S F1_S F2_S F3_S F4_S DRAIN_S; do
  if ! [[ "${!v}" =~ ^[0-9]+$ ]]; then
    echo "$v deve ser um número inteiro de segundos (recebido: '${!v}')." >&2; exit 1
  fi
done
if [ "$F1_S" -le "$START_DELAY" ] 2>/dev/null; then
  echo "AVISO: F1_S (${F1_S} s) não é maior que START_DELAY (${START_DELAY} s):" \
       "a publicação começaria depois do fim do warm-up." >&2
fi
export RUN_ID PORT RATE QOS PAYLOAD_SIZE START_DELAY ACK_TIMEOUT
export FLOOD_MODE FLOOD_RATE FLOOD_MAX_LIVE FLOOD_MAX_INFLIGHT FLOOD_TIMEOUT FLOOD_PAYLOAD_SIZE
export BROKER_CPUS CLIENT_CPUS ATTACKER_CPUS

cd "$(dirname "$0")/.."
PY="$PWD/.venv/bin/python"
RAW="data/raw"
PREFIX="${RAW}/${RUN_ID}"
PHASES="${PREFIX}_phases.csv"
META="${PREFIX}_meta.json"

if compgen -G "${PREFIX}_*" > /dev/null; then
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

# ------------------------------------------------------------ limpeza e falha
STARTED=0        # 1 depois que esta execução criou arquivos
META_DONE=0      # 1 depois que a etapa 'end' do meta foi gravada
COLLECTOR_PIDS=()

stop_collectors() {
  # SIGTERM em vez de SIGINT: processos em segundo plano de scripts bash
  # ignoram SIGINT. Se em 10 s um coletor não sair, força o encerramento.
  local pid
  for pid in "${COLLECTOR_PIDS[@]}"; do
    kill -TERM "$pid" 2>/dev/null || true
  done
  for pid in "${COLLECTOR_PIDS[@]}"; do
    for _ in $(seq 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -KILL "$pid" 2>/dev/null || true
  done
  COLLECTOR_PIDS=()
}

finish_meta() {
  if [ "$META_DONE" = "0" ] && [ -f "$META" ]; then
    "$PY" monitor/run_meta.py end --out "$META" --phases "$PHASES" \
      --containers broker,subscriber,publisher,attacker --status "$1" || true
  fi
  META_DONE=1
}

move_to_failures() {
  mkdir -p "${RAW}/falhas"
  mv -f "${PREFIX}_"* "${RAW}/falhas/" 2>/dev/null || true
  echo "Arquivos desta execução movidos para ${RAW}/falhas/." >&2
}

cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  stop_collectors
  if [ "$STARTED" = "1" ] && [ "$rc" != "0" ] && [ "$META_DONE" = "0" ]; then
    finish_meta "interrompido (código $rc)"
    move_to_failures
  fi
  docker compose --profile flood down --remove-orphans > /dev/null 2>&1 || true
  exit "$rc"
}
trap cleanup EXIT
trap 'echo; echo "Interrompido: limpando..."; exit 130' INT TERM

fail() {
  echo
  echo "---------- logs (broker, publisher, subscriber) ----------"
  docker compose logs broker publisher subscriber || true
  stop_collectors
  finish_meta "falha: $1"
  move_to_failures
  echo
  echo "FALHA: $1" >&2
  exit 1
}

now_ns() { date +%s%N; }
mark() { echo "$1,$2" >> "$PHASES"; }

# Espera um CSV ter pelo menos uma linha de dados (até $2 segundos)
wait_first_sample() {
  local f="$1" limit="$2" i
  for i in $(seq $((limit * 5))); do
    if [ -f "$f" ] && [ "$(wc -l < "$f")" -ge 2 ]; then return 0; fi
    sleep 0.2
  done
  return 1
}

# ------------------------------------------------------------ preparação
docker compose down --remove-orphans > /dev/null 2>&1 || true

echo "== Cenário ${SCENARIO}, condição ${CONDITION} (CONF=${CONF_DIR}, porta ${PORT}, TLS=${USE_TLS}, AUTH=${USE_AUTH}) =="
echo "   fases: F0 ${F0_S} s | F1 ${F1_S} s | F2 ${F2_S} s | F3 ${F3_S} s | F4 ${F4_S} s | dreno ${DRAIN_S} s"
echo "   carga: ${RATE} msg/s, QoS ${QOS}, ~${PAYLOAD_SIZE} B, início ${START_DELAY} s após conectar"
echo "   CPUs: broker ${BROKER_CPUS} | clientes ${CLIENT_CPUS} | atacante ${ATTACKER_CPUS} | energia ${ENERGIA}$( [ "$STRICT" = "1" ] && echo ' (estrito)')"
[ "$FLOOD" = "1" ] && echo "   ataque: ${FLOOD_MODE} a ${FLOOD_RATE}/s (max_live ${FLOOD_MAX_LIVE}, max_inflight ${FLOOD_MAX_INFLIGHT})"

# Imagens dos clientes construídas antes da linha do tempo, para o build não
# cair dentro de nenhuma fase.
if [ "$FLOOD" = "1" ]; then
  docker compose --profile flood build -q subscriber publisher attacker
else
  docker compose build -q subscriber publisher
fi

STARTED=1
CLIENT_BASE=$(awk '/^FROM/ {print $2; exit}' clients/Dockerfile)
if ! "$PY" monitor/run_meta.py start --out "$META" \
  --run-id "$RUN_ID" --scenario "$SCENARIO" --condition "$CONDITION" \
  --energia "$ENERGIA" --lat-us "$LAT_US" $( [ "$STRICT" = "1" ] && echo --strict ) \
  --param CONF_DIR="$CONF_DIR" --param PORT="$PORT" \
  --param USE_TLS="$USE_TLS" --param USE_AUTH="$USE_AUTH" \
  --param RATE="$RATE" --param QOS="$QOS" --param PAYLOAD_SIZE="$PAYLOAD_SIZE" \
  --param START_DELAY="$START_DELAY" --param ACK_TIMEOUT="$ACK_TIMEOUT" \
  $( [ "$FLOOD" = "1" ] && echo --param FLOOD_MODE="$FLOOD_MODE" --param FLOOD_RATE="$FLOOD_RATE" \
       --param FLOOD_MAX_LIVE="$FLOOD_MAX_LIVE" --param FLOOD_MAX_INFLIGHT="$FLOOD_MAX_INFLIGHT" \
       --param FLOOD_TIMEOUT="$FLOOD_TIMEOUT" ) \
  --param F0_S="$F0_S" --param F1_S="$F1_S" --param F2_S="$F2_S" \
  --param F3_S="$F3_S" --param F4_S="$F4_S" --param DRAIN_S="$DRAIN_S" \
  --param BROKER_CPUS="$BROKER_CPUS" --param CLIENT_CPUS="$CLIENT_CPUS" \
  --param ATTACKER_CPUS="$ATTACKER_CPUS" \
  --param CLIENT_BASE_IMAGE="$CLIENT_BASE"; then
  fail "checagens do início não passaram (STRICT=1): ver os AVISOS acima."
fi

echo "phase,t_ns" > "$PHASES"

# ------------------------------------------------------------ F0: só o broker
docker compose up -d --no-build broker

"$PY" monitor/collect_stats.py --container broker --out "${PREFIX}_res.csv" &
COLLECTOR_PIDS+=($!)
"$PY" monitor/collect_host.py --out "${PREFIX}_host.csv" --lat-us "$LAT_US" \
  --containers "broker,subscriber,publisher$( [ "$FLOOD" = "1" ] && echo ,attacker )" &
COLLECTOR_PIDS+=($!)

# Broker pronto: a linha "mosquitto version ... running" aparece no log.
ready=0
for _ in $(seq 75); do
  # captura antes de testar: com pipefail, `logs | grep -q` pode falhar por SIGPIPE
  blog=$(docker compose logs broker 2>/dev/null || true)
  if [[ "$blog" == *version*running* ]]; then ready=1; break; fi
  sleep 0.2
done
[ "$ready" = "1" ] || echo "AVISO: não encontrei 'running' no log do broker em 15 s; seguindo." >&2

wait_first_sample "${PREFIX}_res.csv" 10 || fail "coletor do broker sem amostras em 10 s."
wait_first_sample "${PREFIX}_host.csv" 10 || fail "coletor do host sem amostras em 10 s."

T_F0=$(now_ns); mark F0 "$T_F0"
echo "[fases] F0 ocioso (${F0_S} s)"
sleep "$F0_S"

# ------------------------------------------------------------ F1 a F4: linha do tempo
T_F1=$(now_ns)
T_F2=$((T_F1 + F1_S * 1000000000))
T_F3=$((T_F2 + F2_S * 1000000000))
T_F4=$((T_F3 + F3_S * 1000000000))
T_END=$((T_F4 + F4_S * 1000000000))
export PUB_STOP_AT_NS="$T_END"
export SUB_STOP_AT_NS=$((T_END + DRAIN_S * 1000000000))
export F3_START_NS="$T_F3"
export F3_STOP_NS="$T_F4"
mark F1 "$T_F1"; mark F2 "$T_F2"; mark F3 "$T_F3"; mark F4 "$T_F4"; mark END "$T_END"

if [ "$FLOOD" = "1" ]; then
  # o atacante sobe junto com os clientes (início de F1) e fica ocioso até F3
  docker compose --profile flood up -d --no-build --no-deps subscriber publisher attacker
else
  docker compose up -d --no-build --no-deps subscriber publisher
fi
TOTAL_S=$((F1_S + F2_S + F3_S + F4_S + DRAIN_S))
echo "[fases] F1 warm-up ${F1_S} s -> F2 linha de base ${F2_S} s -> F3 ${F3_S} s -> F4 ${F4_S} s (~${TOTAL_S} s no total)"

# `docker wait` devolve o código de saída mesmo se o contêiner já tiver
# terminado (ao contrário de `docker compose wait`).
SUB_RC=$(docker wait subscriber 2>/dev/null || echo 99)
PUB_RC=$(docker wait publisher 2>/dev/null || echo 99)
ATK_RC=0
if [ "$FLOOD" = "1" ]; then
  ATK_RC=$(docker wait attacker 2>/dev/null || echo 99)
fi

stop_collectors

if [ "$SUB_RC" != "0" ] || [ "$PUB_RC" != "0" ]; then
  fail "assinante saiu com código ${SUB_RC}; publicador com código ${PUB_RC}; atacante ${ATK_RC}."
fi
if [ "$FLOOD" = "1" ] && [ "$ATK_RC" != "0" ]; then
  echo "AVISO: atacante saiu com código ${ATK_RC} (execução mantida; conferir _atk.csv)." >&2
fi

finish_meta ok
docker compose logs broker publisher subscriber $( [ "$FLOOD" = "1" ] && echo attacker )
docker compose --profile flood down --remove-orphans > /dev/null 2>&1 || true
"$PY" analysis/quick_check.py "$PREFIX"
