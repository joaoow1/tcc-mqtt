#!/usr/bin/env bash
# Fixa o gerenciamento de energia da CPU durante as medições e restaura ao sair.
#
#   - governor "performance" em todas as CPUs;
#   - frequência mínima = frequência máxima (sem rampa de frequência);
#   - bloqueia os estados de repouso que levam mais de LAT_US microssegundos
#     para despertar (pedido de QoS em /dev/cpu_dma_latency, mantido enquanto
#     este script estiver rodando).
#
# Motivo: no lote cal1, com o gerenciamento padrão, a latência e a CPU por
# mensagem mudavam de patamar conforme a carga, porque os núcleos dormiam
# em estados profundos entre mensagens. Com tudo fixo (diagnóstico diag_pm),
# o efeito desapareceu.
#
# Uso: deixe rodando em um terminal próprio durante o lote e aperte Ctrl+C
# ao terminar. A frequência mínima volta ao valor original e o bloqueio de
# repouso é liberado. O governor fica em "performance" até o próximo boot.
#   sudo ./scripts/energia_fixa.sh
#   sudo LAT_US=10 ./scripts/energia_fixa.sh     # padrão: 10 us

set -euo pipefail

CPU_SYS="${CPU_SYS:-/sys/devices/system/cpu}"
LAT_US="${LAT_US:-10}"
QOS_DEV="${QOS_DEV:-/dev/cpu_dma_latency}"

if [ "$(id -u)" != "0" ]; then
  echo "Rode com sudo: sudo $0" >&2
  exit 1
fi

MAX=$(cat "$CPU_SYS/cpu0/cpufreq/cpuinfo_max_freq")
ORIG_MIN=$(cat "$CPU_SYS/cpu0/cpufreq/scaling_min_freq")

restore() {
  for f in "$CPU_SYS"/cpu*/cpufreq/scaling_min_freq; do echo "$ORIG_MIN" > "$f"; done
  echo
  echo "Restaurado: frequência mínima ${ORIG_MIN} kHz; bloqueio de repouso liberado."
}
trap restore EXIT
trap 'exit 130' INT TERM HUP     # sai pelo caminho normal, que executa o restore

for f in "$CPU_SYS"/cpu*/cpufreq/scaling_governor; do echo performance > "$f"; done
for f in "$CPU_SYS"/cpu*/cpufreq/scaling_min_freq; do echo "$MAX" > "$f"; done

blocked=""
for st in "$CPU_SYS"/cpu0/cpuidle/state*; do
  [ "$(cat "$st/latency")" -gt "$LAT_US" ] && blocked+="$(cat "$st/name") "
done

echo "Energia fixa: governor performance, frequência mínima = máxima (${MAX} kHz)."
echo "Estados de repouso bloqueados (despertar > ${LAT_US} us): ${blocked:-nenhum}"
echo "Deixe este terminal aberto durante o lote. Ctrl+C restaura."

# O pedido de QoS vale enquanto o arquivo estiver aberto
python3 - "$QOS_DEV" "$LAT_US" << 'EOF'
import os, signal, struct, sys, time
# Ctrl+C, terminal fechado ou kill: sair limpo (o pedido de QoS cai ao fechar o arquivo)
signal.signal(signal.SIGINT, signal.default_int_handler)
for sig in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(sig, lambda *_: sys.exit(0))
fd = os.open(sys.argv[1], os.O_WRONLY)
os.write(fd, struct.pack("i", int(sys.argv[2])))
try:
    while True:
        time.sleep(3600)
except KeyboardInterrupt:
    pass
EOF
