#!/usr/bin/env python3
"""Gera o plano da COLETA PRINCIPAL (análise confirmatória) ou do ensaio geral.

30 blocos × 12 células (s1–s4 × C0/C1/C2), ordem sorteada dentro de cada bloco,
semente fixa gravada no cabeçalho. 360 execuções. Para o ensaio geral, use
--tag ensaio --blocks 1 (12 execuções, ~38 min) para checar o ambiente e o
pipeline antes de liberar a coleta.

Parâmetros fixados pelos pilotos (ver plano_analise_v1.1 §10):
  carga normal      RATE = 800 msg/s (um publicador)
  intensidade       FLOOD_RATE = 200 tentativas/s (única para os quatro cenários)
  fases             F0 10 · F1 10 (warm-up, descartado) · F2 30 · F3 60 · F4 45 · dreno 5
  sem fixação de CPUs; TLS 1.3; connection_messages false na medição.

C0 e as células de ataque usam a MESMA linha do tempo completa (em C0 a F3 não
tem atacante e serve de controle de deriva temporal).

Uso:
  python scripts/plano_principal.py                          # principal, 30 blocos
  python scripts/plano_principal.py --tag ensaio --blocks 1  # ensaio geral (12)
  python scripts/plano_principal.py --stdout
"""
import argparse
import os
import random
import sys

SEED = 20261018
RATE = 800
FLOOD_RATE = 200
SCENARIOS = ["s1", "s2", "s3", "s4"]
CONDITIONS = ["C0", "C1", "C2"]
PHASES = {"F0_S": 10, "F1_S": 10, "F2_S": 30, "F3_S": 60, "F4_S": 45, "DRAIN_S": 5}


def cells():
    return [(s, c) for s in SCENARIOS for c in CONDITIONS]   # 12


def line(tag, block, scen, cond):
    if cond == "C0":
        rid = f"{tag}_b{block:02d}_{scen}_C0_r{RATE:04d}"
        env = {"RATE": RATE, **PHASES}
    else:
        rid = f"{tag}_b{block:02d}_{scen}_{cond}_f{FLOOD_RATE:04d}_r{RATE:04d}"
        env = {"RATE": RATE, "FLOOD_RATE": FLOOD_RATE, **PHASES}
    return f"{rid} {scen} {cond} " + " ".join(f"{k}={v}" for k, v in env.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="principal")
    ap.add_argument("--blocks", type=int, default=30)
    ap.add_argument("--stdout", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    rng = random.Random(SEED)
    lines = [f"# plano {args.tag} | semente {SEED} | {args.blocks} blocos | gerado por scripts/plano_principal.py",
             f"# RATE={RATE} FLOOD_RATE={FLOOD_RATE} | fases {PHASES} | 12 celulas/bloco | sem cpuset"]
    for b in range(1, args.blocks + 1):
        cs = cells()
        rng.shuffle(cs)
        lines.append(f"# bloco {b}: {len(cs)} execucoes")
        lines += [line(args.tag, b, *c) for c in cs]
    text = "\n".join(lines) + "\n"

    if args.stdout:
        sys.stdout.write(text)
        return 0
    out = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "..", "data", "raw", f"{args.tag}_plano.txt"))
    if os.path.exists(out) and not args.force:
        print(f"{out} ja existe (use --force; nao faca isso com o lote em andamento).", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write(text)
    n = sum(1 for l in lines if not l.startswith("#"))
    print(f"{n} execucoes -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
