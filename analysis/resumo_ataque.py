#!/usr/bin/env python3
"""Resumo do lote exploratório de calibração do ataque (cal_atk1 e similares).

PILOTO: os números servem para escolher a intensidade do ataque, a fixação de
CPUs e confirmar a viabilidade da carga normal; não entram nos testes de
hipótese.

Uso (com o .venv ativo):
  python analysis/resumo_ataque.py cal_atk1
  python analysis/resumo_ataque.py cal_atk1 --raw data/raw --out data/processed

Lê data/raw/<TAG>_*_meta.json (só execuções com status ok) e os CSVs de cada
execução. Grava:
  <out>/<TAG>_execucoes.csv   uma linha por execução
  <out>/<TAG>_por_celula.csv  médias por cenário × condição × arranjo × carga × taxa
e mostra as tabelas principais na tela.

Métricas por execução (fases pelo _phases.csv; latência e perda pelo instante
de envio, como no quick_check.py):
  L50_F2, L50_F3, L95_F3      latência legítima (ms)
  dL                          ln(L50_F3 / L50_F2)  (degradação; plano v1)
  perda_F3                    % de mensagens enviadas em F3 sem chegada
  cpu_F2, cpu_F3, dCPU        CPU do broker (% de 1 núcleo; cpu_total_ns)
  host_F3, host_max_F3        ocupação da máquina em F3 (média e maior amostra)
  cpu_quente_F3               CPU lógica mais ocupada em F3 (média da fase)
  atk_cpu_F3, cli_cpu_F3      CPU do atacante e dos clientes legítimos em F3
  alvo, efetiva, razao        taxa-alvo, taxa efetiva (abertas+recusadas por
                              segundo de F3) e efetiva/alvo
  saturated, timeout, error   tentativas não lançadas/sem resposta/com erro
  hs50, hs95                  latência do handshake (connected, ms)
  retomadas                   sessões TLS retomadas (esperado 0)
  deep_n                      usos de repouso profundo na execução (esperado 0)
Em C0 (viabilidade da carga normal, F2 a F4):
  oferta                      mensagens publicadas / (RATE × duração)
  perda_total                 % sem chegada
  L95_tend                    inclinação do L95 por janela de 10 s (% por minuto,
                              relativa ao L95 médio); tendência de alta = positiva
"""
import argparse
import glob
import json
import os
import re
import sys

import numpy as np
import pandas as pd

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 40)


def interp_cpu(res, a, b):
    if res is None or len(res) < 2 or a < res["t_ns"].iloc[0] or b > res["t_ns"].iloc[-1]:
        return np.nan
    t = (res["t_ns"] - a).to_numpy(dtype=float)
    c = res["cpu_total_ns"].to_numpy(dtype=float)
    return 100.0 * (np.interp(b - a, t, c) - np.interp(0.0, t, c)) / (b - a)


def window(df, col, a, b):
    return df[(df[col] >= a) & (df[col] < b)]


def layout_of(params, run_id):
    m = re.search(r"_(P\d+)$", run_id)
    if m:
        return m.group(1)
    cpus = {str(params.get(k, "")) for k in ("BROKER_CPUS", "CLIENT_CPUS", "ATTACKER_CPUS")}
    return "P0" if cpus <= {"0-3", ""} else "P?"


def summarize_run(prefix, meta):
    p = meta.get("params", {})
    rid = meta["run_id"]
    ph = pd.read_csv(f"{prefix}_phases.csv")
    tb = dict(zip(ph["phase"], ph["t_ns"].astype("int64")))
    out = {
        "run_id": rid,
        "bloco": int(m.group(1)) if (m := re.search(r"_b(\d+)_", rid)) else np.nan,
        "cenario": meta["scenario"], "condicao": meta["condition"],
        "arranjo": layout_of(p, rid),
        "rate": p.get("RATE"), "alvo": p.get("FLOOD_RATE") if meta["condition"] != "C0" else np.nan,
        "commit": (meta.get("git") or {}).get("commit", "")[:7],
        "dirty": (meta.get("git") or {}).get("dirty"),
        "avisos": "; ".join((meta.get("avisos_start") or []) + ((meta.get("end") or {}).get("avisos_end") or [])),
    }

    pub = pd.read_csv(f"{prefix}_pub.csv", usecols=["seq", "t_pub_ns"])
    sub = pd.read_csv(f"{prefix}_sub.csv", usecols=["seq", "t_recv_ns", "latency_ms"])
    first = sub.sort_values("t_recv_ns").drop_duplicates("seq", keep="first")
    lat_by_seq = first.set_index("seq")["latency_ms"]

    def legit(a, b):
        s = window(pub, "t_pub_ns", a, b)
        lats = lat_by_seq.reindex(s["seq"]).dropna()
        n = len(s)
        return {
            "n": n,
            "loss": 100.0 * (n - len(lats)) / n if n else np.nan,
            "L50": lats.median() if len(lats) else np.nan,
            "L95": lats.quantile(0.95) if len(lats) else np.nan,
        }

    f2, f3, f4 = legit(tb["F2"], tb["F3"]), legit(tb["F3"], tb["F4"]), legit(tb["F4"], tb["END"])
    out.update({
        "L50_F2": f2["L50"], "L50_F3": f3["L50"], "L50_F4": f4["L50"],
        "L95_F2": f2["L95"], "L95_F3": f3["L95"],
        "dL": np.log(f3["L50"] / f2["L50"]) if f2["L50"] and f3["L50"] else np.nan,
        "perda_F3": f3["loss"],
    })

    res = pd.read_csv(f"{prefix}_res.csv").sort_values("t_ns") if os.path.exists(f"{prefix}_res.csv") else None
    out["cpu_F2"] = interp_cpu(res, tb["F2"], tb["F3"])
    out["cpu_F3"] = interp_cpu(res, tb["F3"], tb["F4"])
    out["dCPU"] = out["cpu_F3"] - out["cpu_F2"]

    host = pd.read_csv(f"{prefix}_host.csv") if os.path.exists(f"{prefix}_host.csv") else None
    if host is not None:
        hcol = "busy_pct" if "busy_pct" in host.columns else "cpu_pct"
        h3 = window(host, "t_ns", tb["F3"], tb["F4"])
        h2 = window(host, "t_ns", tb["F2"], tb["F3"])
        out["host_F2"] = h2[hcol].mean()
        out["host_F3"] = h3[hcol].mean()
        out["host_max_F3"] = h3[hcol].max()
        percpu = [c for c in host.columns if re.fullmatch(r"busy\d+_pct", c)]
        if percpu and len(h3):
            means = h3[percpu].mean()
            out["cpu_quente_F3"] = f"{means.idxmax().replace('busy', 'cpu').replace('_pct', '')}={means.max():.0f}%"
        for name, col in (("atk_cpu", ["cg_attacker_pct"]), ("cli_cpu", ["cg_publisher_pct", "cg_subscriber_pct"])):
            cols = [c for c in col if c in host.columns and host[c].notna().any()]
            out[f"{name}_F2"] = sum(h2[c].mean() for c in cols) if cols else np.nan
            out[f"{name}_F3"] = sum(h3[c].mean() for c in cols) if cols else np.nan
        out["deep_n"] = int(host["deep_n"].sum()) if "deep_n" in host.columns else np.nan

    atk_path = f"{prefix}_atk.csv"
    if meta["condition"] != "C0" and os.path.exists(atk_path):
        atk = pd.read_csv(atk_path)
        f3s = (tb["F4"] - tb["F3"]) / 1e9
        counts = atk["outcome"].value_counts()
        reached = int(counts.get("connected", 0) + counts.get("refused", 0))
        ok = atk.loc[atk["outcome"] == "connected", "hs_ms"]
        out.update({
            "efetiva": reached / f3s,
            "razao": reached / f3s / float(out["alvo"]) if out["alvo"] else np.nan,
            "connected": int(counts.get("connected", 0)), "refused": int(counts.get("refused", 0)),
            "saturated": int(counts.get("saturated", 0)), "timeout": int(counts.get("timeout", 0)),
            "error": int(counts.get("error", 0)),
            "hs50": ok.median() if len(ok) else np.nan,
            "hs95": ok.quantile(0.95) if len(ok) else np.nan,
            "retomadas": int((atk["resumed"] == 1).sum()) if "resumed" in atk.columns else np.nan,
        })

    if meta["condition"] == "C0":
        a, b = tb["F2"], tb["END"]
        s = window(pub, "t_pub_ns", a, b)
        lats = lat_by_seq.reindex(s["seq"])
        rate = float(p.get("RATE") or np.nan)
        out["oferta"] = len(s) / (rate * (b - a) / 1e9)
        out["perda_total"] = 100.0 * lats.isna().mean() if len(s) else np.nan
        bins = ((s["t_pub_ns"] - a) // 10_000_000_000).to_numpy()
        l95 = pd.Series(lats.to_numpy()).groupby(bins).quantile(0.95).dropna()
        if len(l95) >= 3:
            slope = np.polyfit(l95.index.to_numpy() * 10 / 60, l95.to_numpy(), 1)[0]  # ms por minuto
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
        status = (meta.get("end") or {}).get("status")
        if status != "ok":
            skipped.append((meta.get("run_id"), status))
            continue
        prefix = mp[: -len("_meta.json")]
        try:
            rows.append(summarize_run(prefix, meta))
        except Exception as e:  # execução incompleta: registra e segue
            skipped.append((meta.get("run_id"), f"erro no resumo: {type(e).__name__}: {e}"))
    if not rows:
        print("Nenhuma execução ok encontrada.", file=sys.stderr)
        return 1
    df = pd.DataFrame(rows)
    os.makedirs(args.out, exist_ok=True)
    df.to_csv(os.path.join(args.out, f"{args.tag}_execucoes.csv"), index=False)

    print(f"{len(df)} execuções ok; {len(skipped)} fora do resumo")
    for rid, st in skipped:
        print(f"  fora: {rid}: {st}")
    if df["dirty"].any():
        print("  ATENÇÃO: há execuções com alterações não commitadas (coluna dirty).")
    if "deep_n" in df.columns and (df["deep_n"].fillna(0) > 0).any():
        print("  ATENÇÃO: repouso profundo usado em", int((df["deep_n"] > 0).sum()), "execuções.")
    av = df[df["avisos"].str.len() > 0]
    if len(av):
        print(f"  {len(av)} execuções com avisos (coluna avisos).")

    atk = df[df["condicao"] != "C0"]
    if len(atk):
        cols = ["dL", "L50_F2", "L50_F3", "perda_F3", "cpu_F2", "cpu_F3", "host_F3", "host_max_F3",
                "atk_cpu_F3", "cli_cpu_F3", "efetiva", "razao", "saturated", "timeout", "error", "hs50"]
        cols = [c for c in cols if c in atk.columns]
        keys = ["cenario", "condicao", "arranjo", "rate", "alvo"]
        g = atk.groupby(keys)[cols].mean().join(atk.groupby(keys).size().rename("n"))
        g.to_csv(os.path.join(args.out, f"{args.tag}_por_celula.csv"))
        show = ["n", "dL", "L50_F3", "perda_F3", "cpu_F3", "host_max_F3", "cli_cpu_F3", "atk_cpu_F3",
                "razao", "saturated", "hs50"]
        print("\nAtaque (médias por célula; dL = ln(L50 F3 / L50 F2); razao = efetiva/alvo):")
        print(g[[c for c in show if c in g.columns]].round(3).to_string())

    c0 = df[df["condicao"] == "C0"]
    if len(c0):
        cols = [c for c in ["oferta", "perda_total", "L50_F2", "L95_F2", "L95_tend", "cpu_F2",
                            "host_F2", "cli_cpu_F2"] if c in c0.columns]
        keys0 = ["cenario", "arranjo", "rate"]
        g0 = c0.groupby(keys0)[cols].mean().join(c0.groupby(keys0).size().rename("n"))
        print("\nCarga normal C0 (viabilidade: oferta >= 0,99, perda 0, L95_tend sem alta):")
        print(g0.round(3).to_string())
        bad = c0[(c0["oferta"] < 0.99) | (c0["perda_total"] > 0)]
        if len(bad):
            print("  Execuções C0 fora do critério:", ", ".join(bad["run_id"]))
    print(f"\n-> {args.out}/{args.tag}_execucoes.csv e _por_celula.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
