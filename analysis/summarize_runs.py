#!/usr/bin/env python3
"""Tabela-mestra da coleta principal: uma linha por execução -> runs.csv.

Lê data/raw/<TAG>_*_meta.json (só status=ok) e os CSVs de cada execução, e
grava <out>/<TAG>_runs.csv com as métricas por fase, as duas taxas do atacante
(lançada e completada), o tempo de recuperação e os indicadores de validade.
Todos os testes de hipótese (analysis/tests.py) partem desta tabela.

Convenções (plano_analise_v1.1 §4, §5, §8):
  latência atribuída por t_pub; entrega por t_recv; duplicatas de QoS 1 pela 1ª
  chegada (seq). CPU do broker pela diferença de cpu_total_ns na fase. T_rec com
  janela w=1s, X=0,15, Y=0,10, N=5. Taxa lançada = (connected+refused+error)/s
  (dose ao broker); taxa completada = (connected+refused)/s.

Uso:
  python analysis/summarize_runs.py principal
  python analysis/summarize_runs.py principal --raw data/raw --out data/processed
"""
import argparse
import glob
import json
import os
import re
import sys

import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 60)

W_S, X_REC, Y_REC, N_REC = 1.0, 0.15, 0.10, 5


def interp_cpu(res, a, b):
    if res is None or len(res) < 2 or a < res["t_ns"].iloc[0] or b > res["t_ns"].iloc[-1]:
        return np.nan
    t = (res["t_ns"] - a).to_numpy(dtype=float)
    c = res["cpu_total_ns"].to_numpy(dtype=float)
    return 100.0 * (np.interp(b - a, t, c) - np.interp(0.0, t, c)) / (b - a)


def window(df, col, a, b):
    return df[(df[col] >= a) & (df[col] < b)]


def phase_latency(pub, lat_by_seq, a, b):
    s = window(pub, "t_pub_ns", a, b)
    lats = lat_by_seq.reindex(s["seq"]).dropna()
    n = len(s)
    return {
        "n_sent": n,
        "loss": 100.0 * (n - len(lats)) / n if n else np.nan,
        "L50": lats.median() if len(lats) else np.nan,
        "L95": lats.quantile(0.95) if len(lats) else np.nan,
    }


def recovery_time(pub, sub, lat_by_seq, tb, w=W_S, X=X_REC, Y=Y_REC, N=N_REC):
    """T_rec em segundos a partir do fim de F3 (= início de F4). NaN = censurado."""
    wns = int(w * 1e9)

    def win_lat(a, b):
        s = window(pub, "t_pub_ns", a, b)
        if not len(s):
            return pd.Series(dtype=float)
        k = ((s["t_pub_ns"] - a) // wns).to_numpy()
        lat = lat_by_seq.reindex(s["seq"]).to_numpy()
        return pd.DataFrame({"k": k, "lat": lat}).groupby("k")["lat"].median()

    def win_deliv(a, b):
        r = window(sub, "t_recv_ns", a, b)
        if not len(r):
            return pd.Series(dtype=float)
        k = ((r["t_recv_ns"] - a) // wns).to_numpy()
        return pd.Series(1, index=k).groupby(level=0).size()

    L2, D2 = win_lat(tb["F2"], tb["F3"]), win_deliv(tb["F2"], tb["F3"])
    if not len(L2) or not len(D2):
        return np.nan
    Lref, Eref = L2.median(), D2.mean()
    if not np.isfinite(Lref) or not Eref:
        return np.nan
    L4, D4 = win_lat(tb["F4"], tb["END"]), win_deliv(tb["F4"], tb["END"])
    nwin = int((tb["END"] - tb["F4"]) // wns)
    run = 0
    for k in range(nwin):
        lk = L4.get(k, np.nan)
        dk = D4.get(k, 0)
        ok = np.isfinite(lk) and lk <= (1 + X) * Lref and dk >= (1 - Y) * Eref
        run = run + 1 if ok else 0
        if run >= N:
            return (k - N + 1) * w
    return np.nan  # censurado (não recuperou dentro de F4)


def summarize_run(prefix, meta):
    p = meta.get("params", {})
    rid = meta["run_id"]
    cond = meta["condition"]
    ph = pd.read_csv(f"{prefix}_phases.csv")
    tb = dict(zip(ph["phase"], ph["t_ns"].astype("int64")))
    git = meta.get("git") or {}
    out = {
        "run_id": rid,
        "bloco": int(m.group(1)) if (m := re.search(r"_b(\d+)_", rid)) else np.nan,
        "cenario": meta["scenario"], "condicao": cond,
        "rate": p.get("RATE"),
        "alvo": p.get("FLOOD_RATE") if cond != "C0" else np.nan,
        "commit": git.get("commit", "")[:7], "dirty": git.get("dirty"),
        "avisos": "; ".join((meta.get("avisos_start") or []) +
                            ((meta.get("end") or {}).get("avisos_end") or [])),
    }

    pub = pd.read_csv(f"{prefix}_pub.csv", usecols=["seq", "t_pub_ns"])
    sub = pd.read_csv(f"{prefix}_sub.csv", usecols=["seq", "t_recv_ns", "latency_ms"])
    first = sub.sort_values("t_recv_ns").drop_duplicates("seq", keep="first")
    lat_by_seq = first.set_index("seq")["latency_ms"]

    f2 = phase_latency(pub, lat_by_seq, tb["F2"], tb["F3"])
    f3 = phase_latency(pub, lat_by_seq, tb["F3"], tb["F4"])
    f4 = phase_latency(pub, lat_by_seq, tb["F4"], tb["END"])
    out.update({
        "L50_F2": f2["L50"], "L50_F3": f3["L50"], "L50_F4": f4["L50"],
        "L95_F2": f2["L95"], "L95_F3": f3["L95"], "L95_F4": f4["L95"],
        "perda_F3": f3["loss"],
        "dL": np.log(f3["L50"] / f2["L50"]) if f2["L50"] and f3["L50"] else np.nan,
        "entrega_F2": window(sub, "t_recv_ns", tb["F2"], tb["F3"])["seq"].nunique() / ((tb["F3"] - tb["F2"]) / 1e9),
        "entrega_F3": window(sub, "t_recv_ns", tb["F3"], tb["F4"])["seq"].nunique() / ((tb["F4"] - tb["F3"]) / 1e9),
        "envio_F3": len(window(pub, "t_pub_ns", tb["F3"], tb["F4"])) / ((tb["F4"] - tb["F3"]) / 1e9),
    })

    res = pd.read_csv(f"{prefix}_res.csv").sort_values("t_ns") if os.path.exists(f"{prefix}_res.csv") else None
    out["cpu_F2"] = interp_cpu(res, tb["F2"], tb["F3"])
    out["cpu_F3"] = interp_cpu(res, tb["F3"], tb["F4"])
    out["dCPU"] = out["cpu_F3"] - out["cpu_F2"]
    if res is not None and "mem_anon_bytes" in res.columns:
        m2 = window(res, "t_ns", tb["F2"], tb["F3"])["mem_anon_bytes"]
        m3 = window(res, "t_ns", tb["F3"], tb["F4"])["mem_anon_bytes"]
        out["mem_F3_delta_mb"] = (m3.max() - m2.mean()) / 1e6 if len(m2) and len(m3) else np.nan

    host = pd.read_csv(f"{prefix}_host.csv") if os.path.exists(f"{prefix}_host.csv") else None
    if host is not None:
        hcol = "busy_pct" if "busy_pct" in host.columns else "cpu_pct"
        h2 = window(host, "t_ns", tb["F2"], tb["F3"])
        h3 = window(host, "t_ns", tb["F3"], tb["F4"])
        out["host_F2"] = h2[hcol].mean()
        out["host_F3"] = h3[hcol].mean()
        out["host_max_F3"] = h3[hcol].max()
        out["host_ok"] = bool(out["host_F3"] < 90) if np.isfinite(out["host_F3"]) else np.nan
        percpu = [c for c in host.columns if re.fullmatch(r"busy\d+_pct", c)]
        if percpu and len(h3):
            means = h3[percpu].mean()
            out["cpu_quente_F3"] = f"{means.idxmax().replace('busy','cpu').replace('_pct','')}={means.max():.0f}%"
        for name, cols in (("atk_cpu", ["cg_attacker_pct"]),
                           ("cli_cpu", ["cg_publisher_pct", "cg_subscriber_pct"])):
            cc = [c for c in cols if c in host.columns and host[c].notna().any()]
            out[f"{name}_F3"] = sum(h3[c].mean() for c in cc) if cc else np.nan
        out["deep_n"] = int(host["deep_n"].sum()) if "deep_n" in host.columns else np.nan

    # tempo de recuperação (todas as condições; em C0 é controle: deve dar ~0)
    out["t_rec_s"] = recovery_time(pub, sub, lat_by_seq, tb)
    out["t_rec_censurado"] = bool(np.isnan(out["t_rec_s"]))

    # atacante
    atk_path = f"{prefix}_atk.csv"
    if cond != "C0" and os.path.exists(atk_path):
        atk = pd.read_csv(atk_path)
        f3s = (tb["F4"] - tb["F3"]) / 1e9
        counts = atk["outcome"].value_counts()
        n_conn = int(counts.get("connected", 0))
        n_ref = int(counts.get("refused", 0))
        n_err = int(counts.get("error", 0))
        n_sat = int(counts.get("saturated", 0))
        lancada = (n_conn + n_ref + n_err) / f3s
        completada = (n_conn + n_ref) / f3s
        alvo = float(out["alvo"]) if out["alvo"] else np.nan
        ok = atk.loc[atk["outcome"] == "connected", "hs_ms"]
        out.update({
            "taxa_lancada": lancada, "taxa_completada": completada,
            "razao_lancada": lancada / alvo if alvo else np.nan,
            "razao_completada": completada / alvo if alvo else np.nan,
            "connected": n_conn, "refused": n_ref, "error": n_err, "saturated": n_sat,
            "hs50": ok.median() if len(ok) else np.nan,
            "hs95": ok.quantile(0.95) if len(ok) else np.nan,
            "retomadas": int((atk["resumed"] == 1).sum()) if "resumed" in atk.columns else np.nan,
        })

    if cond == "C0":
        a, b = tb["F2"], tb["END"]
        s = window(pub, "t_pub_ns", a, b)
        lats = lat_by_seq.reindex(s["seq"])
        rate = float(p.get("RATE") or np.nan)
        out["oferta"] = len(s) / (rate * (b - a) / 1e9) if rate else np.nan
        out["perda_total"] = 100.0 * lats.isna().mean() if len(s) else np.nan
        bins = ((s["t_pub_ns"] - a) // 10_000_000_000).to_numpy()
        l95 = pd.Series(lats.to_numpy()).groupby(bins).quantile(0.95).dropna()
        if len(l95) >= 3:
            slope = np.polyfit(l95.index.to_numpy() * 10 / 60, l95.to_numpy(), 1)[0]
            out["L95_tend"] = 100.0 * slope / l95.mean()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()

    metas = sorted(glob.glob(os.path.join(args.raw, f"{args.tag}_*_meta.json")))
    rows, skipped = [], []
    for mp in metas:
        with open(mp) as f:
            meta = json.load(f)
        if (meta.get("end") or {}).get("status") != "ok":
            skipped.append((meta.get("run_id"), (meta.get("end") or {}).get("status")))
            continue
        try:
            rows.append(summarize_run(mp[:-len("_meta.json")], meta))
        except Exception as e:
            skipped.append((meta.get("run_id"), f"erro: {type(e).__name__}: {e}"))
    if not rows:
        print("Nenhuma execução ok encontrada.", file=sys.stderr)
        return 1

    df = pd.DataFrame(rows)
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, f"{args.tag}_runs.csv")
    df.to_csv(path, index=False)
    print(f"{len(df)} execuções -> {path}  ({len(skipped)} fora)")
    for rid, st in skipped:
        print(f"  fora: {rid}: {st}")

    # avisos de validade
    if "dirty" in df and df["dirty"].fillna(False).any():
        print("  ATENÇÃO: execuções com árvore suja (dirty).")
    if "deep_n" in df and (df["deep_n"].fillna(0) > 0).any():
        print(f"  ATENÇÃO: repouso profundo em {int((df['deep_n']>0).sum())} execução(ões).")
    if "host_ok" in df and (df["host_ok"] == False).any():  # noqa: E712
        print(f"  ATENÇÃO: host ≥ 90% em F3 em {int((df['host_ok']==False).sum())} execução(ões).")
    atk = df[df["condicao"] != "C0"]
    if "razao_lancada" in atk and (atk["razao_lancada"] < 0.95).any():
        print(f"  NOTA: taxa lançada < 95% do alvo em {int((atk['razao_lancada']<0.95).sum())} célula(s) de ataque.")
    # resumo rápido por célula
    keys = ["cenario", "condicao", "alvo"]
    show = [c for c in ["dL", "L50_F3", "cpu_F3", "host_max_F3", "t_rec_s",
                        "razao_lancada", "razao_completada"] if c in atk.columns]
    if len(atk):
        print("\nMédias por célula de ataque:")
        print(atk.groupby(keys)[show].mean().round(3).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
