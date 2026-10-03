#!/usr/bin/env bash
# Lote de calibração da carga normal (PILOTO: não entra na análise confirmatória).
#
# Varre taxas de publicação SOMENTE no cenário s1, em blocos com ordem sorteada,
# chamando scripts/run_scenario.sh a cada execução. Rodar só s1 é proposital:
# a carga normal não pode ser escolhida olhando diferenças entre cenários
# (plano de análise, seção 10).
#
# Uso (notebook na tomada e PARADO durante o lote):
#   cd ~/tcc-mqtt
#   systemd-inhibit --what=sleep:idle --who=tcc-mqtt --why="lote de calibracao" \
#       ./scripts/calibra_carga_s1.sh
#
# Conferir a ordem sem rodar nada:   DRY_RUN=1 ./scripts/calibra_carga_s1.sh
# Retomar após interrupção: rode o mesmo comando; execuções com _sub.csv são puladas.
#
# Variáveis opcionais: RATES, BLOCKS, PAUSE, SEED, TAG, FORCE=1 (ignora as checagens).

set -uo pipefail          # sem -e: uma execução com falha não derruba o lote

cd "$(dirname "$0")/.."
PY="$PWD/.venv/bin/python"

RATES="${RATES:-10 25 50 100 200 400 800 1200}"
BLOCKS="${BLOCKS:-10}"
PAUSE="${PAUSE:-10}"
SEED="${SEED:-20261003}"
TAG="${TAG:-cal1}"
OUT="data/raw"
LOG="$OUT/${TAG}_lote.log"
META="$OUT/${TAG}_meta.txt"
ORDER="$OUT/${TAG}_ordem.txt"
mkdir -p "$OUT"

# --- checagens de validade (plano, seção 8) ---------------------------------
gov=$(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null | sort -u | tr '\n' ' ')
ac="?"
for d in /sys/class/power_supply/*; do
  [ "$(cat "$d/type" 2>/dev/null)" = "Mains" ] && ac=$(cat "$d/online" 2>/dev/null)
done
problems=""
[ "$gov" = "performance " ] || problems+="  governor = '${gov}' (esperado: performance)\n"
[ "$ac" = "1" ]             || problems+="  alimentação: notebook fora da tomada ou não detectado (online=${ac})\n"
grep -qF '${RATE:-' docker-compose.yml || problems+="  docker-compose.yml não lê RATE do ambiente\n"
if [ -n "$problems" ] && [ "${FORCE:-0}" != "1" ] && [ "${DRY_RUN:-0}" != "1" ]; then
  printf "Lote não iniciado:\n%b" "$problems" >&2
  exit 1
fi

# --- ordem sorteada, gravada para reprodutibilidade e retomada --------------
if [ ! -f "$ORDER" ]; then
  "$PY" - "$SEED" "$BLOCKS" $RATES > "$ORDER" << 'PYEOF'
import random, sys
seed, blocks, rates = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
rng = random.Random(seed)
for b in range(1, blocks + 1):
    order = rates[:]
    rng.shuffle(order)
    for r in order:
        print(b, r)
PYEOF
fi
total=$(wc -l < "$ORDER")

if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "DRY_RUN: $total execuções; estimativa ~$(( total * (55 + PAUSE) / 60 )) min. Primeiras linhas (bloco taxa):"
  head -n 12 "$ORDER"
  [ -n "$problems" ] && printf "Atenção, o lote real não iniciaria por:\n%b" "$problems"
  exit 0
fi

# --- metadados do lote -------------------------------------------------------
{
  echo "inicio: $(date -Iseconds)"
  echo "commit: $(git rev-parse --short HEAD 2>/dev/null) (alterações não commitadas: $(git status --porcelain 2>/dev/null | wc -l))"
  echo "governor: ${gov} | na tomada: ${ac}"
  echo "kernel: $(uname -r) | docker: $(docker version --format '{{.Server.Version}}' 2>/dev/null)"
  echo "taxas: ${RATES} | blocos: ${BLOCKS} | pausa: ${PAUSE} s | semente: ${SEED}"
  [ -n "$problems" ] && printf "AVISOS (FORCE=1):\n%b" "$problems"
} >> "$META"

echo "Lote ${TAG}: ${total} execuções, estimativa ~$(( total * (55 + PAUSE) / 60 )) min. Log: ${LOG}"
start=$(date +%s); ok=0; fail=0; skip=0; streak=0; i=0

# fd 3: o arquivo de ordem não pode ser lido pelo stdin, senão o docker compose
# consome as linhas restantes e o lote termina antes da hora
while read -r block rate <&3; do
  i=$((i + 1))
  id=$(printf "%s_s1_r%04d_b%02d" "$TAG" "$rate" "$block")
  if [ -e "$OUT/${id}_sub.csv" ]; then skip=$((skip + 1)); continue; fi

  echo "[$(date +%H:%M:%S)] ($i/$total) $id" | tee -a "$LOG"
  if RATE="$rate" ./scripts/run_scenario.sh s1 "$id" < /dev/null >> "$LOG" 2>&1; then
    ok=$((ok + 1)); streak=0
  else
    fail=$((fail + 1)); streak=$((streak + 1))
    echo "    FALHOU (ver ${LOG})" | tee -a "$LOG"
    if [ "$streak" -ge 3 ]; then
      echo "Três falhas seguidas: lote interrompido para não gastar a noite à toa." | tee -a "$LOG"
      break
    fi
  fi
  sleep "$PAUSE"
done 3< "$ORDER"

elapsed=$(( ($(date +%s) - start) / 60 ))
summary="fim: $(date -Iseconds) | ok: ${ok} | falhas: ${fail} | puladas: ${skip} | ${elapsed} min"
echo "$summary" | tee -a "$LOG" "$META"
