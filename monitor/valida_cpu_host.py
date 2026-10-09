#!/usr/bin/env python3
"""Valida a medida de CPU do host (collect_host.py) contra uma carga conhecida.

Um processo filho, fixado numa CPU lógica, alterna trabalho e espera com ciclo
de 50% em vários períodos (0,5 a 10 ms). Para cada período, compara três
medidas da ocupação da CPU escolhida:

  verdade   tempo de execução do filho no escalonador (/proc/<pid>/schedstat,
            em ns, sem amostragem no tique) + ocupação de fundo da CPU
  busy      medida nova do collect_host.py (1 - ocioso/tempo de parede)
  legacy    cálculo antigo do psutil (tempo ocupado amostrado no tique)

Rodar com o energia_fixa.sh ativo e a máquina parada, como nas medições:
  python monitor/valida_cpu_host.py                 # CPU 1, 6 s por período
  python monitor/valida_cpu_host.py --cpu 3 --secs 8

Resultado esperado: busy próximo da verdade em todos os períodos; legacy
pode se afastar em alguns (efeito do tique). A tabela vai para a tela e, com
--out, para um CSV (apêndice da monografia).
"""
import argparse
import csv
import multiprocessing as mp
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect_host import read_proc_stat, legacy_busy_total  # noqa: E402


def worker(cpu, period_s, duty, secs, ready):
    os.sched_setaffinity(0, {cpu})
    ready.set()
    end = time.perf_counter() + secs
    busy_s = period_s * duty
    nxt = time.perf_counter()
    while True:
        t0 = time.perf_counter()
        if t0 >= end:
            break
        while time.perf_counter() - t0 < busy_s:
            pass
        nxt += period_s
        rest = nxt - time.perf_counter()
        if rest > 0:
            time.sleep(rest)
        else:
            nxt = time.perf_counter()


def runtime_ns(pid):
    with open(f"/proc/{pid}/schedstat") as f:
        return int(f.read().split()[0])


def cpu_window(cpu, fn):
    """Executa fn() e devolve (busy%, legacy%, segundos) da CPU no intervalo."""
    a = read_proc_stat(0)[cpu]
    m0 = time.monotonic()
    extra = fn()
    m1 = time.monotonic()
    b = read_proc_stat(0)[cpu]
    dt = m1 - m0
    idle = (b["idle"] + b["iowait"]) - (a["idle"] + a["iowait"])
    busy = 100.0 * (1.0 - idle / dt)
    lb_a, lt_a = legacy_busy_total(a)
    lb_b, lt_b = legacy_busy_total(b)
    legacy = 100.0 * (lb_b - lb_a) / (lt_b - lt_a) if lt_b > lt_a else float("nan")
    return busy, legacy, dt, extra


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cpu", type=int, default=1)
    ap.add_argument("--secs", type=float, default=6.0)
    ap.add_argument("--duty", type=float, default=0.5)
    ap.add_argument("--periods-ms", default="0.5,1,2,4,10")
    ap.add_argument("--out")
    args = ap.parse_args()

    # o próprio medidor fica fora da CPU medida
    others = set(range(os.cpu_count())) - {args.cpu}
    if others:
        os.sched_setaffinity(0, others)

    print(f"CPU medida: {args.cpu} | ciclo {args.duty:.0%} | {args.secs} s por período")
    bg_busy, bg_legacy, _, _ = cpu_window(args.cpu, lambda: time.sleep(3))
    print(f"fundo (sem carga, 3 s): busy {bg_busy:.1f}% | legacy {bg_legacy:.1f}%\n")
    print(f"{'período':>8s} {'verdade':>8s} {'busy':>7s} {'legacy':>7s} {'erro busy':>10s} {'erro legacy':>12s}")

    rows = []
    for pm in [float(x) for x in args.periods_ms.split(",")]:
        ready = mp.Event()
        p = mp.Process(target=worker, args=(args.cpu, pm / 1000, args.duty, args.secs + 2, ready))
        p.start()
        ready.wait()
        time.sleep(1.0)   # o filho entra em regime

        def measure():
            r0 = runtime_ns(p.pid)
            t0 = time.monotonic()
            time.sleep(args.secs)
            return (runtime_ns(p.pid) - r0) / 1e9 / (time.monotonic() - t0) * 100.0

        busy, legacy, dt, child_pct = cpu_window(args.cpu, measure)
        p.join()
        truth = min(100.0, child_pct + bg_busy)
        rows.append({"periodo_ms": pm, "verdade_pct": truth, "busy_pct": busy,
                     "legacy_pct": legacy, "erro_busy": busy - truth, "erro_legacy": legacy - truth})
        print(f"{pm:6.1f}ms {truth:7.1f}% {busy:6.1f}% {legacy:6.1f}% "
              f"{busy - truth:+9.1f} {legacy - truth:+11.1f}")

    if args.out:
        with open(args.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
