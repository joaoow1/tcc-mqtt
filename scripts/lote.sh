#!/usr/bin/env bash
# Executa um lote de execuções descrito num arquivo de plano.
#
# O plano tem uma execução por linha, na ordem em que devem rodar (a ordem
# sorteada é responsabilidade do gerador do plano, ex.: scripts/plano_cal_atk1.py):
#
#   <RUN_ID> <cenario> <condicao> [VAR=valor ...]
#   cal_atk1_b01_s3_C1_f0400_P1 s3 C1 RATE=1600 FLOOD_RATE=400 BROKER_CPUS=0 ...
#
# Linhas vazias e começadas por # são ignoradas. As variáveis VAR=valor são
# repassadas ao scripts/run_scenario.sh (só nomes em MAIÚSCULAS).
#
# Uso (notebook na tomada e PARADO durante o lote):
#   terminal 1:  sudo ./scripts/energia_fixa.sh        (fica aberto até o fim)
#   terminal 2:  cd ~/tcc-mqtt
#                systemd-inhibit --what=sleep:idle --who=tcc-mqtt --why="lote" \
#                    ./scripts/lote.sh data/raw/cal_atk1_plano.txt
#
# Conferir sem rodar:  DRY_RUN=1 ./scripts/lote.sh data/raw/<TAG>_plano.txt
# Retomar: rode o mesmo comando; execuções com _meta.json em data/raw/ são
# puladas (execuções com falha vão para data/raw/falhas/ e são refeitas).
#
# Cada execução roda com STRICT=1: o run_scenario.sh recusa a execução se a
# energia não estiver fixa, o governor não for performance ou o notebook
# estiver fora da tomada. O lote também recusa começar com alterações não
# commitadas (o commit de cada execução vai para o _meta.json).
#
# Variáveis opcionais: PAUSE (10 s), ENERGIA (fixa|padrao), LAT_US (10),
# OVERHEAD_S (20, para a estimativa de tempo), FORCE=1 (ignora as checagens
# do início do lote; as de cada execução continuam valendo, salvo STRICT=0).

set -uo pipefail          # sem -e: uma execução com falha não derruba o lote

PLAN="${1:-}"
if [ -z "$PLAN" ] || [ ! -f "$PLAN" ]; then
  echo "Uso: $0 <arquivo de plano>   (ex.: data/raw/cal_atk1_plano.txt)" >&2
  exit 1
fi
PLAN="$(realpath "$PLAN")"
cd "$(dirname "$0")/.."

PAUSE="${PAUSE:-10}"
ENERGIA="${ENERGIA:-fixa}"
LAT_US="${LAT_US:-10}"
OVERHEAD_S="${OVERHEAD_S:-20}"
STRICT="${STRICT:-1}"
CPU_SYS="${CPU_SYS:-/sys/devices/system/cpu}"
OUT="data/raw"
TAG="$(basename "$PLAN" .txt)"; TAG="${TAG%_plano}"
LOG="$OUT/${TAG}_lote.log"
META="$OUT/${TAG}_meta.txt"
mkdir -p "$OUT"

deep_usage() {
  local total=0 st
  for st in "$CPU_SYS"/cpu*/cpuidle/state*; do
    [ -r "$st/latency" ] || continue
    [ "$(cat "$st/latency")" -gt "$LAT_US" ] && total=$((total + $(cat "$st/usage")))
  done
  echo "$total"
}

# --- leitura e validação do plano ---------------------------------------------
mapfile -t LINES < <(grep -vE '^[[:space:]]*(#|$)' "$PLAN")
total=${#LINES[@]}
est_s=0
bad=""
for line in "${LINES[@]}"; do
  read -r id cen cond rest <<< "$line"
  [[ "$cen" =~ ^s[1-4]$ ]] || bad+="  cenário inválido: $line\n"
  [[ "$cond" =~ ^C[0-2]$ ]] || bad+="  condição inválida: $line\n"
  [[ "$id" =~ ^[A-Za-z0-9_.-]+$ ]] || bad+="  RUN_ID inválido: $line\n"
  f0=10 f1=10 f2=30 f3=60 f4=60 dr=5
  for kv in $rest; do
    [[ "$kv" =~ ^[A-Z][A-Z0-9_]*=[^[:space:]]*$ ]] || bad+="  variável inválida '$kv': $line\n"
    case "$kv" in F0_S=*) f0=${kv#*=};; F1_S=*) f1=${kv#*=};; F2_S=*) f2=${kv#*=};;
                  F3_S=*) f3=${kv#*=};; F4_S=*) f4=${kv#*=};; DRAIN_S=*) dr=${kv#*=};; esac
  done
  est_s=$((est_s + f0 + f1 + f2 + f3 + f4 + dr + OVERHEAD_S + PAUSE))
done
dups=$(printf "%s\n" "${LINES[@]}" | awk '{print $1}' | sort | uniq -d | head -3)
[ -n "$dups" ] && bad+="  RUN_ID repetido: $dups\n"
if [ -n "$bad" ]; then
  printf "Plano com problemas:\n%b" "$bad" >&2
  exit 1
fi

# --- checagens de validade do lote -----------------------------------------------
gov=$(cat "$CPU_SYS"/cpu*/cpufreq/scaling_governor 2>/dev/null | sort -u | tr '\n' ' ')
ac="?"
for d in "${POWER_SYS:-/sys/class/power_supply}"/*; do
  [ "$(cat "$d/type" 2>/dev/null)" = "Mains" ] && ac=$(cat "$d/online" 2>/dev/null)
done
problems=""
[ "$gov" = "performance " ] || problems+="  governor = '${gov}' (esperado: performance)\n"
[ "$ac" = "1" ]             || problems+="  alimentação: notebook fora da tomada ou não detectado (online=${ac})\n"
if [ "$ENERGIA" = "fixa" ]; then
  maxf=$(cat "$CPU_SYS/cpu0/cpufreq/cpuinfo_max_freq" 2>/dev/null)
  minf=$(cat "$CPU_SYS"/cpu*/cpufreq/scaling_min_freq 2>/dev/null | sort -u | tr '\n' ' ')
  [ -n "$maxf" ] && [ "$minf" = "$maxf " ] || problems+="  frequência mínima '${minf}' diferente da máxima '${maxf}' (rode: sudo ./scripts/energia_fixa.sh)\n"
  pgrep -f "^python3? - /dev/cpu_dma_latency" > /dev/null || problems+="  bloqueio de repouso profundo não está ativo (rode: sudo ./scripts/energia_fixa.sh)\n"
fi
dirty=$(git status --porcelain 2>/dev/null | wc -l)
[ "$dirty" = "0" ] || problems+="  ${dirty} alteração(ões) não commitada(s) no Git (git status)\n"
done_n=0
for line in "${LINES[@]}"; do
  read -r id _ <<< "$line"
  [ -e "$OUT/${id}_meta.json" ] && done_n=$((done_n + 1))
done

if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "DRY_RUN: ${total} execuções no plano (${done_n} já feitas); estimativa ~$(( est_s / 60 )) min no total."
  echo "Primeiras linhas:"; printf "  %s\n" "${LINES[@]:0:8}"
  [ -n "$problems" ] && printf "Atenção, o lote real não iniciaria por:\n%b" "$problems"
  exit 0
fi
if [ -n "$problems" ] && [ "${FORCE:-0}" != "1" ]; then
  printf "Lote não iniciado:\n%b" "$problems" >&2
  exit 1
fi

# --- metadados do lote ----------------------------------------------------------
{
  echo "inicio: $(date -Iseconds) | plano: ${PLAN} ($(sha256sum "$PLAN" | cut -c1-12))"
  echo "commit: $(git rev-parse --short HEAD 2>/dev/null) (alterações não commitadas: ${dirty})"
  echo "governor: ${gov} | na tomada: ${ac} | energia: ${ENERGIA} | freq. mínima: $(cat "$CPU_SYS"/cpu*/cpufreq/scaling_min_freq 2>/dev/null | sort -u | tr '\n' ' ')"
  echo "kernel: $(uname -r) | docker: $(docker version --format '{{.Server.Version}}' 2>/dev/null)"
  echo "execuções: ${total} (${done_n} já feitas) | pausa: ${PAUSE} s | STRICT=${STRICT}"
  [ -n "$problems" ] && printf "AVISOS (FORCE=1):\n%b" "$problems"
} >> "$META"

echo "Lote ${TAG}: ${total} execuções (${done_n} já feitas), estimativa ~$(( est_s / 60 )) min. Log: ${LOG}"
start=$(date +%s); ok=0; fail=0; skip=0; streak=0; i=0
deep_start=$(deep_usage)

for line in "${LINES[@]}"; do
  i=$((i + 1))
  read -r id cen cond rest <<< "$line"
  if [ -e "$OUT/${id}_meta.json" ]; then skip=$((skip + 1)); continue; fi
  echo "[$(date +%H:%M:%S)] ($i/$total) $id" | tee -a "$LOG"
  # shellcheck disable=SC2086  # $rest são pares VAR=valor já validados
  if env STRICT="$STRICT" ENERGIA="$ENERGIA" LAT_US="$LAT_US" $rest \
       ./scripts/run_scenario.sh "$cen" "$id" "$cond" < /dev/null >> "$LOG" 2>&1; then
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
done

elapsed=$(( ($(date +%s) - start) / 60 ))
deep_delta=$(( $(deep_usage) - deep_start ))
summary="fim: $(date -Iseconds) | ok: ${ok} | falhas: ${fail} | puladas: ${skip} | ${elapsed} min | usos de repouso profundo no lote: ${deep_delta}"
if [ "$ENERGIA" = "fixa" ] && [ "$deep_delta" -gt 0 ]; then
  summary+=" | AVISO: o bloqueio de repouso não ficou ativo o lote inteiro"
fi
echo "$summary" | tee -a "$LOG" "$META"
