#!/usr/bin/env python3
"""Coleta, a cerca de 1 Hz, a CPU total do host, a CPU por CPU lógica,
a frequência e a temperatura, para detectar saturação da máquina e
variações de frequência durante uma execução.

Roda no host, com o .venv do projeto, em paralelo ao collect_stats.py.
Encerra com SIGINT ou SIGTERM. O CSV é gravado a cada amostra.

Colunas:
  t_ns            relógio do host (time.time_ns), o mesmo das mensagens
  cpu_pct         CPU total da máquina, 0-100 (média das CPUs lógicas)
  user_pct, system_pct, softirq_pct, iowait_pct
                  divisão do tempo de CPU da máquina, 0-100. O softirq
                  inclui o processamento de rede do kernel, que nem
                  sempre é cobrado do cgroup do broker.
  cpuN_pct        CPU lógica N, 0-100
  freqN_mhz       frequência atual da CPU lógica N
  temp_pkg_c      temperatura do pacote (coretemp), se disponível

Uso:
  python monitor/collect_host.py --out data/raw/<RUN_ID>_host.csv
"""
import argparse
import csv
import signal
import sys
import time

import psutil

PERIOD_S = 1.0
stop = False


def _stop(signum, frame):
    global stop
    stop = True


def read_temp_pkg():
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    entries = temps.get("coretemp", [])
    for e in entries:
        if e.label.startswith("Package"):
            return e.current
    if entries:
        return max(e.current for e in entries)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    n_cpu = psutil.cpu_count(logical=True)
    header = (["t_ns", "cpu_pct", "user_pct", "system_pct", "softirq_pct", "iowait_pct"]
              + [f"cpu{i}_pct" for i in range(n_cpu)]
              + [f"freq{i}_mhz" for i in range(n_cpu)]
              + ["temp_pkg_c"])

    # A primeira chamada sem intervalo só fixa a referência; os valores
    # seguintes medem o intervalo desde a chamada anterior.
    psutil.cpu_percent(percpu=True)
    psutil.cpu_times_percent()

    n = 0
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        print(f"[host] coletando -> {args.out}", flush=True)
        next_t = time.monotonic() + PERIOD_S
        while not stop:
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            if stop:
                break
            next_t += PERIOD_S

            t_ns = time.time_ns()
            per_cpu = psutil.cpu_percent(percpu=True)
            tp = psutil.cpu_times_percent()
            try:
                freqs = [fr.current for fr in psutil.cpu_freq(percpu=True)]
            except (AttributeError, OSError, TypeError):
                freqs = []
            if len(freqs) != n_cpu:
                freqs = [""] * n_cpu
            temp = read_temp_pkg()

            row = ([t_ns, f"{sum(per_cpu) / len(per_cpu):.2f}",
                    f"{tp.user:.2f}", f"{tp.system:.2f}",
                    f"{getattr(tp, 'softirq', 0.0):.2f}", f"{getattr(tp, 'iowait', 0.0):.2f}"]
                   + [f"{p:.1f}" for p in per_cpu]
                   + [f"{x:.0f}" if x != "" else "" for x in freqs]
                   + [f"{temp:.1f}" if temp is not None else ""])
            w.writerow(row)
            f.flush()
            n += 1
    print(f"[host] {n} amostras gravadas", flush=True)


if __name__ == "__main__":
    sys.exit(main())
