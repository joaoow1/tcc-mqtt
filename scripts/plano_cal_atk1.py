#!/usr/bin/env python3
"""Gera o plano do lote exploratório cal_atk1 (calibração do ataque).

PILOTO: não entra na análise confirmatória. Serve para decidir, antes da
coleta principal:
  1. a intensidade do ataque (FLOOD_RATE): até onde o atacante sustenta a
     taxa-alvo e a partir de onde o broker degrada, em s1 (mais barato) e s3
     (mais caro, handshake TLS), nos dois modos de flood (C1 e C2);
  2. a carga normal: 800 ou 1600 msg/s. Os testes de 08/10 mostraram que os
     clientes legítimos em Python gastam ~1 núcleo lógico a 1600 msg/s com TLS,
     o que aumenta a contenção sob ataque. A escolha segue a CPU dos clientes e a
     estabilidade em C0, nunca a diferença entre cenários;
  3. a viabilidade da carga normal nos quatro cenários (execuções C0, com a
     linha do tempo completa).

Sem fixação de CPUs: o arranjo P1 (broker 0 | clientes 2 | atacante 1,3) foi
descartado em 08/10, porque os clientes saturaram a CPU 2 já na linha de base
(teste dev_v2_s3c1).

Execuções de ataque com linha do tempo encurtada (F0 5 s, F1 10, F2 20, F3 30,
F4 30): o objetivo é a curva de intensidade, não o tempo de recuperação.

A ordem é sorteada dentro de cada bloco (semente fixa, gravada no cabeçalho do
plano). Uso:
  python scripts/plano_cal_atk1.py              # grava data/raw/cal_atk1_plano.txt
  python scripts/plano_cal_atk1.py --stdout     # só mostra
"""
import argparse
import os
import random
import sys

TAG = "cal_atk1"
SEED = 20261008
BLOCKS = 2
RATES = [800, 1600]                                    # carga normal (msg/s)
FLOOD_RATES = [25, 50, 100, 200, 400, 800, 1600]       # tentativas de conexão por segundo
ATK_SCENARIOS = ["s1", "s3"]
ATK_CONDITIONS = ["C1", "C2"]
C0_SCENARIOS = ["s1", "s2", "s3", "s4"]
ATK_PHASES = {"F0_S": 5, "F1_S": 10, "F2_S": 20, "F3_S": 30, "F4_S": 30, "DRAIN_S": 5}


def cells():
    out = []
    for rate in RATES:
        for scen in ATK_SCENARIOS:
            for cond in ATK_CONDITIONS:
                for fr in FLOOD_RATES:
                    out.append((scen, cond, fr, rate))
        for scen in C0_SCENARIOS:
            out.append((scen, "C0", None, rate))
    return out


def line(block, scen, cond, fr, rate):
    if cond == "C0":
        rid = f"{TAG}_b{block:02d}_{scen}_C0_r{rate:04d}"
        env = {"RATE": rate}
    else:
        rid = f"{TAG}_b{block:02d}_{scen}_{cond}_f{fr:04d}_r{rate:04d}"
        env = {"RATE": rate, "FLOOD_RATE": fr, **ATK_PHASES}
    return f"{rid} {scen} {cond} " + " ".join(f"{k}={v}" for k, v in env.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdout", action="store_true")
    ap.add_argument("--force", action="store_true", help="sobrescreve um plano existente")
    args = ap.parse_args()

    rng = random.Random(SEED)
    lines = [f"# plano {TAG} | semente {SEED} | {BLOCKS} blocos | gerado por scripts/plano_cal_atk1.py",
             f"# carga normal {RATES} msg/s | taxas de flood {FLOOD_RATES} | sem fixação de CPUs"]
    for b in range(1, BLOCKS + 1):
        cs = cells()
        rng.shuffle(cs)
        lines.append(f"# bloco {b}: {len(cs)} execuções")
        lines += [line(b, *c) for c in cs]
    text = "\n".join(lines) + "\n"

    if args.stdout:
        sys.stdout.write(text)
        return 0
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw", f"{TAG}_plano.txt")
    out = os.path.normpath(out)
    if os.path.exists(out) and not args.force:
        print(f"{out} já existe (use --force para sobrescrever; não faça isso com o lote em andamento).",
              file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write(text)
    n = sum(1 for l in lines if not l.startswith("#"))
    print(f"{n} execuções -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
