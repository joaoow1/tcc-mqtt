"""Conferência rápida de uma execução (roda no host, com o .venv ativo).

Uso:
    python analysis/quick_check.py data/raw/teste

Lê <prefixo>_pub.csv, <prefixo>_sub.csv e, se existirem, <prefixo>_res.csv,
<prefixo>_host.csv e <prefixo>_phases.csv.
Mostra envio, entrega, perda, latência, CPU e memória: primeiro o resumo da
execução inteira e, quando há fases, uma tabela por fase.
Serve para validar o ambiente; não é a análise estatística final
(que será feita por analysis/summarize_runs.py).
"""
import os
import sys

import numpy as np
import pandas as pd

prefix = sys.argv[1] if len(sys.argv) > 1 else "data/raw/teste"
pub = pd.read_csv(f"{prefix}_pub.csv", dtype={"t_ack_ns": "Int64"})  # ns não cabe em float
sub = pd.read_csv(f"{prefix}_sub.csv")

sent = len(pub)
unique_recv = sub["seq"].nunique()
duplicates = len(sub) - unique_recv
loss_pct = 100 * (sent - unique_recv) / sent if sent else float("nan")

t0, t1 = pub["t_pub_ns"].min(), pub["t_pub_ns"].max()
pub_span_s = (t1 - t0) / 1e9
sub_span_s = (sub["t_recv_ns"].max() - sub["t_recv_ns"].min()) / 1e9
lat = sub["latency_ms"]

print(f"Mensagens enviadas:   {sent} (chamadas a publish)")
if "t_ack_ns" in pub.columns:  # CSVs a partir de 01/10/2026
    acked = pub["t_ack_ns"].dropna()
    print(f"Confirmadas:          {len(acked)} (QoS 1: PUBACK; QoS 0: escritas no socket)")
print(f"Mensagens recebidas:  {unique_recv} (duplicadas: {duplicates})")
print(f"Perda:                {loss_pct:.2f} %")
if pub_span_s:
    print(f"Taxa de publicação:   {sent / pub_span_s:.2f} msg/s (chamadas a publish)")
if "t_ack_ns" in pub.columns and len(acked) > 1:
    ack_span_s = (acked.max() - acked.min()) / 1e9
    print(f"Taxa de envio:        {len(acked) / ack_span_s:.2f} msg/s (confirmadas)")
if sub_span_s:
    print(f"Taxa de entrega:      {unique_recv / sub_span_s:.2f} msg/s")
print(f"Latência (ms): média {lat.mean():.3f} | mediana {lat.median():.3f} | "
      f"p95 {lat.quantile(0.95):.3f} | máx {lat.max():.3f}")

res_path = f"{prefix}_res.csv"
if os.path.exists(res_path):
    res = pd.read_csv(res_path)
    res["mem_mib"] = res["mem_bytes"] / 2**20
    has_anon = "mem_anon_bytes" in res.columns and res["mem_anon_bytes"].notna().any()
    if has_anon:
        res["anon_mib"] = res["mem_anon_bytes"] / 2**20
    load = res[(res["t_ns"] >= t0) & (res["t_ns"] <= t1)]
    idle = res[res["t_ns"] < t0]
    n_cpus = int(res["n_cpus"].iloc[0]) if len(res) else 0

    print(f"\nRecursos do broker ({len(res)} amostras; 100% = 1 núcleo, máx {n_cpus * 100}%)")
    for label, part in (("ocioso (antes da carga)", idle), ("durante a carga", load)):
        if len(part):
            anon = f" | anônima {part['anon_mib'].mean():6.2f} MiB" if has_anon else ""
            print(f"  {label:24s} CPU média {part['cpu_pct'].mean():6.2f} % | "
                  f"máx {part['cpu_pct'].max():6.2f} % | "
                  f"memória média {part['mem_mib'].mean():6.2f} MiB{anon} | n={len(part)}")
        else:
            print(f"  {label:24s} sem amostras")
    if has_anon:
        print("  (memória = convenção do docker stats, inclui cache de arquivos ativo;"
              " anônima = métrica da análise)")
else:
    res = None
    print("\n(sem arquivo de recursos: rode pelo scripts/run_scenario.sh)")


# ------------------------------------------------------------ resumo por fase
phases_path = f"{prefix}_phases.csv"
if os.path.exists(phases_path):
    ph = pd.read_csv(phases_path)
    tb = dict(zip(ph["phase"], ph["t_ns"].astype("int64")))
    order = ["F0", "F1", "F2", "F3", "F4", "END"]
    names = {"F0": "F0 ocioso", "F1": "F1 warm-up*", "F2": "F2 base",
             "F3": "F3 ataque", "F4": "F4 pós"}
    host_path = f"{prefix}_host.csv"
    host = pd.read_csv(host_path) if os.path.exists(host_path) else None

    # Primeira chegada de cada seq (duplicatas de QoS 1 descartadas)
    first = sub.sort_values("t_recv_ns").drop_duplicates("seq", keep="first")
    lat_by_seq = first.set_index("seq")["latency_ms"]
    ack = pub["t_ack_ns"].dropna().astype("int64") if "t_ack_ns" in pub.columns else None

    def cpu_in(a, b):
        """CPU média do broker em [a, b), em % de um núcleo, pela diferença de
        cpu_total_ns interpolada linearmente nas fronteiras."""
        if res is None or len(res) < 2 or a < res["t_ns"].min() or b > res["t_ns"].max():
            return float("nan")
        t = (res["t_ns"] - a).to_numpy(dtype=float)
        c = res["cpu_total_ns"].to_numpy(dtype=float)
        dc = np.interp(b - a, t, c) - np.interp(0.0, t, c)
        return 100.0 * dc / (b - a)

    print("\nPor fase (latência e perda pelo instante de envio; entrega pelo de chegada)")
    host_col = None
    if host is not None:
        host_col = "busy_pct" if "busy_pct" in host.columns else "cpu_pct"
    has_cg = host is not None and any(c.startswith("cg_") for c in host.columns)
    print(f"  {'fase':12s} {'dur s':>6s} {'env':>6s} {'rec':>6s} {'perda%':>7s} "
          f"{'L50 ms':>7s} {'L95 ms':>7s} {'envio/s':>8s} {'entr/s':>7s} "
          f"{'CPU%':>6s} {'anon MiB':>8s} {'host%':>6s} {'hmax%':>6s} {'MHz':>5s}"
          + (f" {'cli%':>6s} {'atk%':>6s} {'deep':>5s}" if has_cg else ""))
    for i in range(5):
        k, k2 = order[i], order[i + 1]
        if k not in tb or k2 not in tb:
            continue
        a, b = tb[k], tb[k2]
        dur = (b - a) / 1e9
        sent_ph = pub[(pub["t_pub_ns"] >= a) & (pub["t_pub_ns"] < b)]
        n_sent = len(sent_ph)
        lats = lat_by_seq.reindex(sent_ph["seq"]).dropna()
        n_rec = len(lats)
        loss = 100 * (n_sent - n_rec) / n_sent if n_sent else float("nan")
        l50 = lats.median() if n_rec else float("nan")
        l95 = lats.quantile(0.95) if n_rec else float("nan")
        send_rate = ((ack >= a) & (ack < b)).sum() / dur if ack is not None else float("nan")
        deliv = ((first["t_recv_ns"] >= a) & (first["t_recv_ns"] < b)).sum() / dur
        cpu = cpu_in(a, b)
        anon = float("nan")
        if res is not None and "anon_mib" in res.columns:
            part = res[(res["t_ns"] >= a) & (res["t_ns"] < b)]
            anon = part["anon_mib"].mean() if len(part) else float("nan")
        hcpu = hmax = hmhz = cli = atk = float("nan")
        deep = ""
        if host is not None:
            hp = host[(host["t_ns"] >= a) & (host["t_ns"] < b)]
            if len(hp):
                hcpu = hp[host_col].mean()
                hmax = hp[host_col].max()
                fcols = [c for c in hp.columns if c.startswith("freq")]
                hmhz = hp[fcols].mean().mean() if fcols else float("nan")
                if has_cg:
                    cc = [c for c in ("cg_publisher_pct", "cg_subscriber_pct")
                          if c in hp.columns and hp[c].notna().any()]
                    cli = sum(hp[c].mean() for c in cc) if cc else float("nan")
                    if "cg_attacker_pct" in hp.columns and hp["cg_attacker_pct"].notna().any():
                        atk = hp["cg_attacker_pct"].mean()
                    deep = int(hp["deep_n"].sum()) if "deep_n" in hp.columns else ""
        print(f"  {names[k]:12s} {dur:6.1f} {n_sent:6d} {n_rec:6d} {loss:7.2f} "
              f"{l50:7.3f} {l95:7.3f} {send_rate:8.2f} {deliv:7.2f} "
              f"{cpu:6.2f} {anon:8.2f} {hcpu:6.1f} {hmax:6.1f} {hmhz:5.0f}"
              + (f" {cli:6.1f} {atk:6.1f} {deep!s:>5s}" if has_cg else ""))
    print(f"  * F1 é descartada na análise. host% = ocupação média da máquina (0-100; coluna {host_col});")
    print("    hmax% = maior amostra de 1 s. cli%/atk% = CPU dos clientes legítimos/atacante (100% = 1 núcleo).")
    print("    deep = usos de repouso profundo (esperado 0 com energia fixa).")

    # ------------------------------------------------------------ atacante
    atk_path = f"{prefix}_atk.csv"
    if os.path.exists(atk_path) and "F3" in tb and "F4" in tb:
        atk_df = pd.read_csv(atk_path)
        f3s = (tb["F4"] - tb["F3"]) / 1e9
        counts = atk_df["outcome"].value_counts().to_dict()
        reached = atk_df[atk_df["outcome"].isin(["connected", "refused"])]
        ok = atk_df[atk_df["outcome"] == "connected"]["hs_ms"]
        print(f"\nAtacante: {len(atk_df)} tentativas em F3 ({f3s:.0f} s) {counts}")
        print(f"  taxa efetiva (abertas+recusadas): {len(reached) / f3s:.1f}/s")
        if len(ok):
            print(f"  handshake (connected): p50 {ok.median():.2f} ms | p95 {ok.quantile(0.95):.2f} ms | máx {ok.max():.2f} ms")
        if "resumed" in atk_df.columns and atk_df["resumed"].notna().any():
            print(f"  sessões TLS retomadas: {int((atk_df['resumed'] == 1).sum())} (esperado 0)")
