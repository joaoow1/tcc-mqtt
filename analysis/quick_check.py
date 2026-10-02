"""Conferência rápida de uma execução (roda no host, com o .venv ativo).

Uso:
    python analysis/quick_check.py data/raw/teste

Lê <prefixo>_pub.csv, <prefixo>_sub.csv e, se existir, <prefixo>_res.csv.
Mostra envio, entrega, perda, latência, CPU e memória.
Serve para validar o ambiente; não é a análise estatística final.
"""
import os
import sys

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
    load = res[(res["t_ns"] >= t0) & (res["t_ns"] <= t1)]
    idle = res[res["t_ns"] < t0]
    n_cpus = int(res["n_cpus"].iloc[0]) if len(res) else 0

    print(f"\nRecursos do broker ({len(res)} amostras; 100% = 1 núcleo, máx {n_cpus * 100}%)")
    for label, part in (("ocioso (antes da carga)", idle), ("durante a carga", load)):
        if len(part):
            print(f"  {label:24s} CPU média {part['cpu_pct'].mean():6.2f} % | "
                  f"máx {part['cpu_pct'].max():6.2f} % | "
                  f"memória média {part['mem_mib'].mean():6.2f} MiB | n={len(part)}")
        else:
            print(f"  {label:24s} sem amostras")
else:
    print("\n(sem arquivo de recursos: rode pelo scripts/run_once.sh)")
