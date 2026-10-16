#!/usr/bin/env python3
"""Testes confirmatórios de H1, H2 e H3 a partir de <TAG>_runs.csv.

Procedimento (plano_analise_v1.1 §6, §7):
  - unidade = execução; n por célula.
  - Shapiro-Wilk em cada grupo (α=0,05) -> t de Welch se ambos normais, senão
    Mann-Whitney U. Bilateral, α=0,05.
  - Holm-Bonferroni dentro de cada família (H1: 12, H2: 8, H3: 4).
  - decisão: rejeita H0 se p_holm < 0,05 E a diferença está na direção prevista.
  - tamanho de efeito: g de Hedges (t) ou rank-bisserial (Mann-Whitney).
  - diferença em unidades físicas com IC 95% por bootstrap (10.000, semente fixa).

Comparações:
  H1 (custo do TLS): s3-s1, s4-s2; C0,C1,C2; métricas L50 e CPU (nível em F3).  12
  H2 (proteção da autenticação): s2-s1, s4-s3; C1,C2; métricas dL e dCPU.         8
  H3 (sensibilidade do handshake): s3-s1, s4-s2; C1; métricas dL e dCPU.          4

Uso:
  python analysis/tests.py principal --raw-dir data/processed
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats

RNG = np.random.default_rng(20261018)
ALPHA = 0.05

# (familia, direcao_esperada: +1 trat>ctrl, -1 trat<ctrl, pares, condicoes, metricas)
FAMILIES = {
    "H1": dict(sign=+1, pairs=[("s3", "s1"), ("s4", "s2")],
               conds=["C0", "C1", "C2"], metrics=["L50_F3", "cpu_F3"]),
    "H2": dict(sign=-1, pairs=[("s2", "s1"), ("s4", "s3")],
               conds=["C1", "C2"], metrics=["dL", "dCPU"]),
    "H3": dict(sign=+1, pairs=[("s3", "s1"), ("s4", "s2")],
               conds=["C1"], metrics=["dL", "dCPU"]),
}


def hedges_g(a, b):
    na, nb = len(a), len(b)
    sp = np.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    if sp == 0:
        return np.nan
    d = (a.mean() - b.mean()) / sp
    return d * (1 - 3 / (4 * (na + nb) - 9))  # correção de Hedges


def rank_biserial(a, b, U):
    return 2 * U / (len(a) * len(b)) - 1  # equivalente ao δ de Cliff


def boot_ci(a, b, stat=np.median, nboot=10000):
    diffs = np.empty(nboot)
    for i in range(nboot):
        diffs[i] = stat(RNG.choice(a, len(a))) - stat(RNG.choice(b, len(b)))
    return np.percentile(diffs, [2.5, 97.5])


def holm(pvals):
    order = np.argsort(pvals)
    m = len(pvals)
    adj = np.empty(m)
    prev = 0.0
    for i, idx in enumerate(order):
        val = (m - i) * pvals[idx]
        prev = adj[idx] = min(1.0, max(val, prev))
    return adj


def one_comparison(df, treat, ctrl, cond, metric, sign):
    a = df[(df.cenario == treat) & (df.condicao == cond)][metric].dropna().to_numpy()
    b = df[(df.cenario == ctrl) & (df.condicao == cond)][metric].dropna().to_numpy()
    if len(a) < 3 or len(b) < 3:
        return None
    na_norm = stats.shapiro(a).pvalue > ALPHA if len(a) <= 5000 else True
    nb_norm = stats.shapiro(b).pvalue > ALPHA if len(b) <= 5000 else True
    if na_norm and nb_norm:
        teste = "Welch"
        st = stats.ttest_ind(a, b, equal_var=False)
        p = st.pvalue
        ef = hedges_g(a, b); efname = "g_Hedges"
    else:
        teste = "MannWhitney"
        st = stats.mannwhitneyu(a, b, alternative="two-sided")
        p = st.pvalue
        ef = rank_biserial(a, b, st.statistic); efname = "rank_biserial"
    diff = np.median(a) - np.median(b)
    lo, hi = boot_ci(a, b)
    return dict(par=f"{treat}-{ctrl}", cond=cond, metrica=metric, teste=teste,
                n_trat=len(a), n_ctrl=len(b), dif_mediana=diff, ic95_lo=lo, ic95_hi=hi,
                efeito=ef, efeito_tipo=efname, p=p, direcao_ok=bool(np.sign(diff) == sign))


def run(df):
    out = []
    for fam, spec in FAMILIES.items():
        rows = []
        for treat, ctrl in spec["pairs"]:
            for cond in spec["conds"]:
                for metric in spec["metrics"]:
                    r = one_comparison(df, treat, ctrl, cond, metric, spec["sign"])
                    if r:
                        r["familia"] = fam
                        rows.append(r)
        if not rows:
            continue
        ps = np.array([r["p"] for r in rows])
        padj = holm(ps)
        for r, pa in zip(rows, padj):
            r["p_holm"] = pa
            r["rejeita_H0"] = bool(pa < ALPHA and r["direcao_ok"])
        out.extend(rows)
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--in-dir", default="data/processed")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    path = os.path.join(args.in_dir, f"{args.tag}_runs.csv")
    df = pd.read_csv(path)
    res = run(df)
    if res.empty:
        print("Nenhuma comparação com n suficiente.", file=sys.stderr)
        return 1
    cols = ["familia", "par", "cond", "metrica", "teste", "n_trat", "n_ctrl",
            "dif_mediana", "ic95_lo", "ic95_hi", "efeito", "efeito_tipo",
            "p", "p_holm", "direcao_ok", "rejeita_H0"]
    res = res[cols]
    outp = os.path.join(args.out, f"{args.tag}_testes.csv")
    res.to_csv(outp, index=False)
    pd.set_option("display.width", 240); pd.set_option("display.max_columns", 30)
    for fam in ["H1", "H2", "H3"]:
        sub = res[res.familia == fam]
        if len(sub):
            print(f"\n=== {fam} ({len(sub)} testes) ===")
            print(sub.drop(columns=["familia"]).round(4).to_string(index=False))
    print(f"\n-> {outp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
