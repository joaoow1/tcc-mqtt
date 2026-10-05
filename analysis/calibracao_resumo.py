"""Resumo do lote de calibração da carga normal (cenário s1, condição C0).

Uso (com o .venv ativo, na raiz do projeto):
    python analysis/calibracao_resumo.py              # lote cal1
    python analysis/calibracao_resumo.py --tag cal1

Lê data/raw/<TAG>_s1_rXXXX_bYY_{phases,sub,pub,res,host}.csv e grava:
    data/processed/<TAG>_execucoes.csv   uma linha por execução e janela
    data/processed/<TAG>_por_taxa.csv    média e DP entre execuções, por taxa
    data/processed/<TAG>_curvas.png      CPU do broker e latência por taxa

Execuções de calibração são pilotos e não entram na análise confirmatória.
Métricas no padrão do plano de análise v1 (seção 4):
  - CPU do broker pela diferença de cpu_total_ns entre as fronteiras da janela
    (interpolação linear entre as amostras de ~1 Hz), em % de um núcleo lógico;
  - latência por mensagem, atribuída à janela pelo instante de envio;
    duplicatas de QoS 1 removidas por seq, mantendo a primeira chegada;
  - perda: enviadas na janela que nunca chegaram.
A janela principal é F2-F4 (toda a carga normal após o warm-up), a mesma que
o plano usa para H1 em C0.
"""
import argparse
import glob
import json
import os
import re
import sys

import numpy as np
import pandas as pd

D_MIN_H1 = 0.99  # efeito mínimo detectável (d) com n=30, poder 80%, 1º passo do Holm em H1 (plano, seção 6)

NAME_RE = re.compile(r"_s1_r(\d+)_b(\d+)_phases\.csv$")


def read_phases(path, f4_default_s):
    """Devolve {índice da fase: início em ns} e o fim de F4 em ns."""
    ph = pd.read_csv(path)
    starts, others = {}, []
    for name, t in zip(ph["phase"].astype(str), ph["t_ns"].astype("int64")):
        m = re.match(r"^\s*F(\d)", name, re.IGNORECASE)
        if m:
            starts[int(m.group(1))] = int(t)
        else:
            others.append(int(t))
    if not all(k in starts for k in (2, 3, 4)):
        raise ValueError(f"fases F2, F3 e F4 não encontradas em {path}: {list(ph['phase'])}")
    later = [t for t in others if t > starts[4]]
    later += [t for k, t in starts.items() if k > 4]
    end = min(later) if later else starts[4] + int(f4_default_s * 1e9)
    return starts, end


def pick(cols, *patterns):
    for p in patterns:
        for c in cols:
            if re.search(p, c, re.IGNORECASE):
                return c
    return None


def window_metrics(a, b, pub, sub, res, host, mem_col, host_cpu_col, freq_cols, temp_col):
    dur = (b - a) / 1e9
    sent = int(((pub["t_pub_ns"] >= a) & (pub["t_pub_ns"] < b)).sum())
    s = sub[(sub["t_pub_ns"] >= a) & (sub["t_pub_ns"] < b)]
    recv = len(s)
    out = {
        "dur_s": dur,
        "enviadas": sent,
        "recebidas": recv,
        "perda_pct": 100.0 * (sent - recv) / sent if sent else np.nan,
        "taxa_ofertada": sent / dur if dur else np.nan,
        "L50_ms": s["latency_ms"].median() if recv else np.nan,
        "L95_ms": s["latency_ms"].quantile(0.95) if recv else np.nan,
    }
    # CPU do broker: CPU-segundos consumidos na janela / duração
    if res is not None and len(res) >= 2 and res["t_ns"].min() <= a and res["t_ns"].max() >= b:
        c = np.interp([a, b], res["t_ns"].to_numpy(dtype=float), res["cpu_total_ns"].to_numpy(dtype=float))
        out["cpu_broker_pct"] = 100.0 * (c[1] - c[0]) / (b - a)
    else:
        out["cpu_broker_pct"] = np.nan
    if res is not None and mem_col:
        r = res[(res["t_ns"] >= a) & (res["t_ns"] < b)]
        out["mem_mib"] = r[mem_col].mean() / 2**20 if len(r) else np.nan
    if host is not None:
        h = host[(host["t_ns"] >= a) & (host["t_ns"] < b)]
        out["host_cpu_pct"] = h[host_cpu_col].mean() if len(h) and host_cpu_col else np.nan
        out["mhz"] = h[freq_cols].mean(axis=1).mean() if len(h) and freq_cols else np.nan
        out["temp_max_c"] = h[temp_col].max() if len(h) and temp_col else np.nan
    return out


def latency_slope(a, b, sub):
    """Inclinação da mediana por segundo da latência ao longo da janela (ms por minuto)."""
    s = sub[(sub["t_pub_ns"] >= a) & (sub["t_pub_ns"] < b)]
    if len(s) < 10:
        return np.nan
    sec = ((s["t_pub_ns"] - a) // 1_000_000_000).astype(int)
    per_s = s.groupby(sec)["latency_ms"].median()
    if len(per_s) < 5:
        return np.nan
    slope_per_s = np.polyfit(per_s.index.to_numpy(dtype=float), per_s.to_numpy(dtype=float), 1)[0]
    return slope_per_s * 60.0


def run_status(prefix):
    path = f"{prefix}_meta.json"
    if not os.path.exists(path):
        return "sem_meta"
    try:
        with open(path) as f:
            return str(json.load(f).get("end", {}).get("status", "desconhecido"))
    except (ValueError, OSError):
        return "meta_ilegivel"


def analyse_run(prefix, rate, block, f4_default_s, detected):
    starts, end = read_phases(f"{prefix}_phases.csv", f4_default_s)
    pub = pd.read_csv(f"{prefix}_pub.csv")
    sub = pd.read_csv(f"{prefix}_sub.csv")
    sub = sub.sort_values("t_recv_ns").drop_duplicates("seq", keep="first")
    res = pd.read_csv(f"{prefix}_res.csv").sort_values("t_ns") if os.path.exists(f"{prefix}_res.csv") else None
    host = pd.read_csv(f"{prefix}_host.csv").sort_values("t_ns") if os.path.exists(f"{prefix}_host.csv") else None

    mem_col = pick(res.columns, r"anon", r"^mem_bytes$", r"mem") if res is not None else None
    host_cpu_col = host_cols = freq_cols = temp_col = None
    if host is not None:
        host_cols = [c for c in host.columns if c != "t_ns"]
        host_cpu_col = host_cols[0] if host_cols else None
        freq_cols = [c for c in host_cols if re.search(r"mhz|freq", c, re.IGNORECASE)]
        temp_col = pick(host_cols, r"temp")
    detected.setdefault("mem", mem_col)
    detected.setdefault("host_cpu", host_cpu_col)
    detected.setdefault("freq", freq_cols)
    detected.setdefault("temp", temp_col)

    status = run_status(prefix)
    windows = [("F2", starts[2], starts[3]), ("F3", starts[3], starts[4]),
               ("F4", starts[4], end), ("F2-F4", starts[2], end)]
    rows = []
    for label, a, b in windows:
        m = window_metrics(a, b, pub, sub, res, host, mem_col, host_cpu_col, freq_cols, temp_col)
        m.update({"run_id": os.path.basename(prefix), "taxa_alvo": rate, "bloco": block,
                  "janela": label, "status": status})
        if label == "F2-F4":
            m["tendencia_L50_ms_por_min"] = latency_slope(a, b, sub)
        rows.append(m)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="cal1")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/processed")
    ap.add_argument("--f4", type=float, default=60.0, help="duração de F4 (s) se o fim não estiver no _phases.csv")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.raw, f"{args.tag}_s1_r*_b*_phases.csv")))
    if not files:
        sys.exit(f"Nenhuma execução encontrada para {args.tag} em {args.raw}")
    os.makedirs(args.out, exist_ok=True)

    detected, rows, problems = {}, [], []
    for ph_path in files:
        m = NAME_RE.search(ph_path)
        if not m:
            continue
        rate, block = int(m.group(1)), int(m.group(2))
        prefix = ph_path[: -len("_phases.csv")]
        try:
            rows += analyse_run(prefix, rate, block, args.f4, detected)
        except Exception as e:  # registra e segue: uma execução ruim não derruba o resumo
            problems.append(f"{os.path.basename(prefix)}: {type(e).__name__}: {e}")

    runs = pd.DataFrame(rows)
    runs.to_csv(os.path.join(args.out, f"{args.tag}_execucoes.csv"), index=False)

    print(f"Execuções lidas: {runs['run_id'].nunique()} | colunas detectadas: memória={detected.get('mem')}, "
          f"CPU do host={detected.get('host_cpu')}, frequência={len(detected.get('freq') or [])} colunas, "
          f"temperatura={detected.get('temp')}")
    bad = runs.loc[runs["status"] != "ok", "run_id"].unique()
    if len(bad):
        print(f"ATENÇÃO: execuções com status diferente de 'ok' (incluídas mesmo assim): {', '.join(bad)}")
    for p in problems:
        print(f"ATENÇÃO: execução ignorada: {p}")

    main_w = runs[runs["janela"] == "F2-F4"]
    g = main_w.groupby("taxa_alvo")
    summary = pd.DataFrame({
        "n": g["run_id"].count(),
        "taxa_ofertada": g["taxa_ofertada"].mean(),
        "cpu_media": g["cpu_broker_pct"].mean(),
        "cpu_dp": g["cpu_broker_pct"].std(),
        "L50_media": g["L50_ms"].mean(),
        "L50_dp": g["L50_ms"].std(),
        "L95_media": g["L95_ms"].mean(),
        "perda_max_pct": g["perda_pct"].max(),
        "tend_L50_ms_min": g["tendencia_L50_ms_por_min"].mean(),
        "mem_mib": g["mem_mib"].mean() if "mem_mib" in main_w else np.nan,
        "host_cpu_pct": g["host_cpu_pct"].mean() if "host_cpu_pct" in main_w else np.nan,
        "mhz": g["mhz"].mean() if "mhz" in main_w else np.nan,
        "temp_max_c": g["temp_max_c"].max() if "temp_max_c" in main_w else np.nan,
    })
    # Diferença mínima detectável em unidades físicas para H1 com n=30 por grupo,
    # supondo nos outros cenários a mesma variabilidade observada aqui em s1.
    summary["dmd_cpu_pp"] = D_MIN_H1 * summary["cpu_dp"]
    summary["dmd_L50_ms"] = D_MIN_H1 * summary["L50_dp"]
    summary.to_csv(os.path.join(args.out, f"{args.tag}_por_taxa.csv"))

    # L50 por fase (média entre execuções), para ver deriva entre F2, F3 e F4
    by_phase = (runs[runs["janela"].isin(["F2", "F3", "F4"])]
                .pivot_table(index="taxa_alvo", columns="janela", values="L50_ms", aggfunc="mean"))

    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 30)
    print("\nPor taxa (janela F2-F4; média entre execuções; CPU em % de um núcleo lógico):")
    cols = ["n", "taxa_ofertada", "cpu_media", "cpu_dp", "L50_media", "L50_dp", "L95_media",
            "perda_max_pct", "tend_L50_ms_min", "dmd_cpu_pp", "dmd_L50_ms"]
    print(summary[cols].round(3).to_string())
    print("\nAmbiente por taxa (média F2-F4):")
    print(summary[["mem_mib", "host_cpu_pct", "mhz", "temp_max_c"]].round(2).to_string())
    print("\nL50 média por fase (ms):")
    print(by_phase.round(3).to_string())
    print("\ndmd = diferença mínima detectável para H1 com n=30 (d=0,99 x DP desta taxa em s1).")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        x = summary.index.to_numpy(dtype=float)
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
        ax1.axhspan(10, 20, color="0.9", label="faixa sugerida no plano (10–20%)")
        ax1.errorbar(x, summary["cpu_media"], yerr=summary["cpu_dp"], marker="o", capsize=3, color="k")
        ax1.set_xscale("log"); ax1.set_xlabel("Taxa de publicação (msg/s)")
        ax1.set_ylabel("CPU do broker (% de um núcleo)"); ax1.legend(loc="upper left", fontsize=8)
        ax2.errorbar(x, summary["L50_media"], yerr=summary["L50_dp"], marker="o", capsize=3, color="k")
        ax2.set_xscale("log"); ax2.set_xlabel("Taxa de publicação (msg/s)")
        ax2.set_ylabel("Latência mediana (ms)")
        for ax in (ax1, ax2):
            ax.grid(alpha=0.3)
        fig.suptitle(f"Calibração da carga normal: cenário s1, condição C0 (média ± DP, n por taxa = {int(summary['n'].min())}–{int(summary['n'].max())})", fontsize=10)
        fig.tight_layout()
        png = os.path.join(args.out, f"{args.tag}_curvas.png")
        fig.savefig(png, dpi=150)
        print(f"\nFigura: {png}")
    except Exception as e:
        print(f"(figura não gerada: {type(e).__name__}: {e})")


if __name__ == "__main__":
    main()
