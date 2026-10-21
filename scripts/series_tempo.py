#!/usr/bin/env python3
"""Figuras de série temporal da coleta principal (reprocessa os brutos).

Para cada célula (cenário × condição), lê as 30 execuções e calcula, por janela
de 1 s alinhada ao início de F2, a latência mediana e a taxa de entrega; depois
promedia entre execuções (média e IC 95% entre execuções). Gera:
  fig4_series_latencia.png   L50 ao longo do tempo em C1 e C2 (4 cenários)
  fig5_series_entrega.png    taxa de entrega ao longo do tempo em C1 e C2

Roda na máquina do autor (os brutos têm vários GB e não cabem no ambiente do
assistente). Uso, com o .venv ativo, na raiz do projeto:
  python scripts/series_tempo.py                 # tag principal, saída em data/processed
  python scripts/series_tempo.py --tag principal --raw data/raw --out data/processed
"""
import argparse
import glob
import json
import os
import re
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.size": 10, "font.family": "DejaVu Sans", "axes.grid": True,
                     "grid.alpha": 0.3, "grid.linewidth": 0.5, "axes.axisbelow": True,
                     "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight"})
COR = {"s1": "#0072B2", "s2": "#56B4E9", "s3": "#D55E00", "s4": "#E69F00"}
ROT = {"s1": "s1 sem seg.", "s2": "s2 auth", "s3": "s3 TLS", "s4": "s4 auth+TLS"}
CEN = ["s1", "s2", "s3", "s4"]
WNS = 1_000_000_000          # janela de 1 s
BMIN, BMAX = -10, 135        # de F1 (-10 s) ao fim de F4, relativo ao início de F2


def per_run(prefix):
    """Retorna (bins, L50_por_bin, entrega_por_bin) alinhados ao início de F2."""
    ph = pd.read_csv(f"{prefix}_phases.csv")
    tb = dict(zip(ph["phase"], ph["t_ns"].astype("int64")))
    f2 = tb["F2"]
    pub = pd.read_csv(f"{prefix}_pub.csv", usecols=["seq", "t_pub_ns"])
    sub = pd.read_csv(f"{prefix}_sub.csv", usecols=["seq", "t_recv_ns", "latency_ms"])
    sub = sub.sort_values("t_recv_ns").drop_duplicates("seq", keep="first")
    lat = sub.set_index("seq")["latency_ms"]
    # latência por janela (atribuída pelo instante de envio)
    kp = np.floor((pub["t_pub_ns"].to_numpy() - f2) / WNS).astype(int)
    dfp = pd.DataFrame({"k": kp, "lat": lat.reindex(pub["seq"]).to_numpy()})
    l50 = dfp.dropna().groupby("k")["lat"].median()
    # entrega por janela (instante de chegada)
    kr = np.floor((sub["t_recv_ns"].to_numpy() - f2) / WNS).astype(int)
    ent = pd.Series(1, index=kr).groupby(level=0).size().astype(float)
    return l50, ent


def aggregate(prefixes):
    """Média e IC95 entre execuções, por janela, para L50 e entrega."""
    accL, accE = {}, {}
    for pf in prefixes:
        try:
            l50, ent = per_run(pf)
        except Exception as e:
            print(f"  aviso: {os.path.basename(pf)}: {e}")
            continue
        for k, v in l50.items():
            if BMIN <= k <= BMAX:
                accL.setdefault(k, []).append(v)
        for k, v in ent.items():
            if BMIN <= k <= BMAX:
                accE.setdefault(k, []).append(v)

    def stat(acc):
        ks = sorted(acc)
        m = np.array([np.mean(acc[k]) for k in ks])
        ci = np.array([1.96 * np.std(acc[k], ddof=1) / np.sqrt(len(acc[k])) if len(acc[k]) > 1 else 0 for k in ks])
        return np.array(ks, float), m, ci
    return stat(accL), stat(accE)


def shade(ax):
    # F2 [0,30), F3 [30,90), F4 [90,135) relativo ao início de F2
    ax.axvspan(30, 90, color="red", alpha=0.07, lw=0)
    ax.axvline(30, color="gray", ls=":", lw=0.8)
    ax.axvline(90, color="gray", ls=":", lw=0.8)
    ax.text(60, ax.get_ylim()[1], "ataque (F3)", ha="center", va="top", fontsize=7, color="gray")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="principal")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    # agrega por célula, só C1 e C2 (séries temporais sob ataque)
    series = {}  # (cond, cen) -> ((kL,mL,ciL),(kE,mE,ciE))
    for cond in ["C1", "C2"]:
        for cen in CEN:
            metas = sorted(glob.glob(os.path.join(args.raw, f"{args.tag}_*_{cen}_{cond}_*_meta.json")))
            prefixes = []
            for mp in metas:
                meta = json.load(open(mp))
                if (meta.get("end") or {}).get("status") == "ok":
                    prefixes.append(mp[:-len("_meta.json")])
            if prefixes:
                print(f"{cen}/{cond}: {len(prefixes)} execuções")
                series[(cond, cen)] = aggregate(prefixes)

    # Figura 4: latência
    fig, ax = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for i, cond in enumerate(["C1", "C2"]):
        for cen in CEN:
            if (cond, cen) in series:
                (k, m, ci), _ = series[(cond, cen)]
                ax[i].plot(k, m, color=COR[cen], label=ROT[cen], lw=1.5)
                ax[i].fill_between(k, m - ci, m + ci, color=COR[cen], alpha=0.2, lw=0)
        ax[i].set_yscale("log"); ax[i].set_xlabel("tempo relativo ao início de F2 (s)")
        ax[i].set_title("C1 flood CONNECT" if cond == "C1" else "C2 flood PUBLISH")
        shade(ax[i])
    ax[0].set_ylabel("latência mediana L50 (ms, escala log)")
    ax[0].legend(ncol=2, fontsize=8)
    fig.suptitle("Latência legítima ao longo da execução (média entre execuções, IC 95%)", fontweight="bold")
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "fig4_series_latencia.png")); plt.close(fig)

    # Figura 5: entrega
    fig, ax = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    for i, cond in enumerate(["C1", "C2"]):
        for cen in CEN:
            if (cond, cen) in series:
                _, (k, m, ci) = series[(cond, cen)]
                ax[i].plot(k, m, color=COR[cen], label=ROT[cen], lw=1.5)
                ax[i].fill_between(k, m - ci, m + ci, color=COR[cen], alpha=0.2, lw=0)
        ax[i].set_xlabel("tempo relativo ao início de F2 (s)")
        ax[i].set_title("C1 flood CONNECT" if cond == "C1" else "C2 flood PUBLISH")
        shade(ax[i])
    ax[0].set_ylabel("taxa de entrega (mensagens/s)")
    ax[0].legend(ncol=2, fontsize=8)
    fig.suptitle("Taxa de entrega ao longo da execução (média entre execuções, IC 95%)", fontweight="bold")
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "fig5_series_entrega.png")); plt.close(fig)

    print(f"-> {args.out}/fig4_series_latencia.png e fig5_series_entrega.png")


if __name__ == "__main__":
    main()
