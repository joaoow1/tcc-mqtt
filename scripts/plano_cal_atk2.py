#!/usr/bin/env python3
"""Gera o plano do lote exploratório cal_atk2 (confirmação de s2 e s4 sob ataque).

PILOTO: não entra na análise confirmatória. Fecha a lacuna do cal_atk1, que só
rodou s1 e s3 sob ataque. Serve para, na intensidade candidata (âncora 200/s,
com 100 e 400 em volta), verificar nos cenários com autenticação:
  1. s2 (só autenticação): o broker rejeita o atacante antes ou depois do hash
     da senha? Se antes, a rejeição é barata e o atacante sustenta taxas mais
     altas; muda a dose entregue ao broker e é o mecanismo previsto para a H2
     sem TLS;
  2. s4 (auth + TLS): confirmar que a rejeição só ocorre após o handshake TLS
     completo (interação prevista no plano: a autenticação não protege quando o
     custo dominante é o handshake), lendo a razão e o dL comparados a s3.

Carga normal fixada em 800 msg/s (decisão do autor em 16/10, após o cal_atk1:
a 1600 os clientes TLS saturam ~1 núcleo em repouso e viram confundidor).
C0 não é regerado: a viabilidade de s2 e s4 a 800 e 1600 já foi medida no
cal_atk1 (oferta 1,0, perda 0).

Linha do tempo de ataque encurtada, idêntica ao cal_atk1 (F0 5, F1 10, F2 20,
F3 30, F4 30, DRAIN 5): o objetivo é a curva de intensidade, não o T_rec.
Sem fixação de CPUs (arranjo P1 descartado em 08/10).

A ordem é sorteada dentro de cada bloco (semente fixa, gravada no cabeçalho).
Uso:
  python scripts/plano_cal_atk2.py              # grava data/raw/cal_atk2_plano.txt
  python scripts/plano_cal_atk2.py --stdout     # só mostra
"""
import argparse
import os
import random
import sys

TAG = "cal_atk2"
SEED = 20261016
BLOCKS = 2
RATES = [800]                                 # carga normal (msg/s); fixada em 800
FLOOD_RATES = [100, 200, 400]                 # em torno da âncora candidata (200/s)
ATK_SCENARIOS = ["s2", "s4"]                  # lacuna do cal_atk1
ATK_CONDITIONS = ["C1", "C2"]
ATK_PHASES = {"F0_S": 5, "F1_S": 10, "F2_S": 20, "F3_S": 30, "F4_S": 30, "DRAIN_S": 5}


def cells():
    out = []
    for rate in RATES:
        for scen in ATK_SCENARIOS:
            for cond in ATK_CONDITIONS:
                for fr in FLOOD_RATES:
                    out.append((scen, cond, fr, rate))
    return out


def line(block, scen, cond, fr, rate):
    rid = f"{TAG}_b{block:02d}_{scen}_{cond}_f{fr:04d}_r{rate:04d}"
    env = {"RATE": rate, "FLOOD_RATE": fr, **ATK_PHASES}
    return f"{rid} {scen} {cond} " + " ".join(f"{k}={v}" for k, v in env.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdout", action="store_true")
    ap.add_argument("--force", action="store_true", help="sobrescreve um plano existente")
    args = ap.parse_args()

    rng = random.Random(SEED)
    lines = [f"# plano {TAG} | semente {SEED} | {BLOCKS} blocos | gerado por scripts/plano_cal_atk2.py",
             f"# carga normal {RATES} msg/s | taxas de flood {FLOOD_RATES} | cenarios {ATK_SCENARIOS} | sem fixação de CPUs"]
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
