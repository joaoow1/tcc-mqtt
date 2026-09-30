#!/usr/bin/env bash
# Legado: equivale a uma execução do cenário (i), sem segurança.
# Mantido só para compatibilidade; use scripts/run_scenario.sh.
#
# Uso:
#   ~/tcc-mqtt/scripts/run_once.sh piloto01

exec "$(dirname "$0")/run_scenario.sh" s1 "${1:-teste}"
