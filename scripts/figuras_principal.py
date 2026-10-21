#!/usr/bin/env python3
"""Figuras de Resultados a partir de data/processed/principal_runs.csv.

Gera (em qualidade de publicação, paleta segura para daltônicos e impressão):
  fig1_h1_regime.png      L50 e CPU do broker por cenário em C0 (custo do TLS em regime)
  fig2_cpu_cenario_cond.png  CPU do broker por cenário × condição (saturação sob ataque)
  fig3_degradacao.png     ΔL e ΔCPU por cenário × condição (H2/H3)
"""
import sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({
    "font.size": 10, "font.family": "DejaVu Sans", "axes.grid": True,
    "grid.alpha": 0.3, "grid.linewidth": 0.5, "axes.axisbelow": True,
    "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight",
})
# Okabe-Ito (seguro para daltônicos)
COR = {"s1": "#0072B2", "s2": "#56B4E9", "s3": "#D55E00", "s4": "#E69F00"}
ROT = {"s1": "s1 sem seg.", "s2": "s2 auth", "s3": "s3 TLS", "s4": "s4 auth+TLS"}
OUT = "/mnt/user-data/outputs/"

d = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/tcc-mqtt/data/processed/principal_runs.csv")
cen = ["s1", "s2", "s3", "s4"]


def ci95(x):
    x = x.dropna().to_numpy()
    if len(x) < 2:
        return (np.nan, np.nan, np.nan)
    m = x.mean(); se = x.std(ddof=1) / np.sqrt(len(x))
    return m, m - 1.96 * se, m + 1.96 * se


# ---- Fig 1: H1 em regime (C0) ----
c0 = d[d.condicao == "C0"]
fig, ax = plt.subplots(1, 2, figsize=(8, 3.4))
for i, (met, lab) in enumerate([("L50_F3", "Latência mediana L50 (ms)"), ("cpu_F3", "CPU do broker (% de um núcleo)")]):
    data = [c0[c0.cenario == s][met].dropna() for s in cen]
    bp = ax[i].boxplot(data, tick_labels=[ROT[s] for s in cen], patch_artist=True, widths=0.6, showfliers=False)
    for patch, s in zip(bp["boxes"], cen):
        patch.set_facecolor(COR[s]); patch.set_alpha(0.75)
    for med in bp["medians"]:
        med.set_color("black")
    ax[i].set_ylabel(lab); ax[i].tick_params(axis="x", rotation=15)
fig.suptitle("Carga normal (C0): custo do TLS em regime", fontweight="bold")
fig.tight_layout()
fig.savefig(OUT + "fig1_h1_regime.png"); plt.close(fig)

# ---- Fig 2: CPU do broker por cenário × condição ----
conds = ["C0", "C1", "C2"]
clab = {"C0": "C0 carga normal", "C1": "C1 flood CONNECT", "C2": "C2 flood PUBLISH"}
fig, ax = plt.subplots(figsize=(7.5, 4))
x = np.arange(len(conds)); w = 0.2
for j, s in enumerate(cen):
    ms, los, his = [], [], []
    for c in conds:
        m, lo, hi = ci95(d[(d.cenario == s) & (d.condicao == c)]["cpu_F3"])
        ms.append(m); los.append(m - lo); his.append(hi - m)
    ax.bar(x + (j - 1.5) * w, ms, w, yerr=[los, his], capsize=2, label=ROT[s], color=COR[s], alpha=0.9)
ax.set_xticks(x); ax.set_xticklabels([clab[c] for c in conds])
ax.set_ylabel("CPU do broker em F3 (% de um núcleo)")
ax.set_title("CPU do broker por cenário e condição (média, IC 95%)", fontweight="bold")
ax.axhline(100, ls=":", c="gray", lw=1); ax.legend(ncol=2, fontsize=8)
fig.tight_layout(); fig.savefig(OUT + "fig2_cpu_cenario_cond.png"); plt.close(fig)

# ---- Fig 3: degradação ΔL e ΔCPU (C1, C2) ----
fig, ax = plt.subplots(1, 2, figsize=(9, 3.8))
conds2 = ["C1", "C2"]
for i, (met, lab) in enumerate([("dL", "ΔL = ln(L50_F3 / L50_F2)"), ("dCPU", "ΔCPU = CPU_F3 − CPU_F2 (pts %)")]):
    x = np.arange(len(conds2)); w = 0.2
    for j, s in enumerate(cen):
        ms, los, his = [], [], []
        for c in conds2:
            m, lo, hi = ci95(d[(d.cenario == s) & (d.condicao == c)][met])
            ms.append(m); los.append(m - lo); his.append(hi - m)
        ax[i].bar(x + (j - 1.5) * w, ms, w, yerr=[los, his], capsize=2, label=ROT[s], color=COR[s], alpha=0.9)
    ax[i].set_xticks(x); ax[i].set_xticklabels([clab[c] for c in conds2])
    ax[i].set_ylabel(lab)
    if met == "dL":
        ax[i].axhline(np.log(2), ls="--", c="gray", lw=1)
        ax[i].text(1.4, np.log(2) + 0.05, "latência dobra", fontsize=7, color="gray")
ax[0].legend(ncol=2, fontsize=8)
fig.suptitle("Degradação dentro da execução sob ataque (média, IC 95%)", fontweight="bold")
fig.tight_layout(); fig.savefig(OUT + "fig3_degradacao.png"); plt.close(fig)

print("figuras:", OUT + "fig1_h1_regime.png,", OUT + "fig2_cpu_cenario_cond.png,", OUT + "fig3_degradacao.png")
