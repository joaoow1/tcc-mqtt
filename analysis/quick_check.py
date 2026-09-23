"""Conferência rápida de uma execução (roda no host, com o .venv ativo).

Uso:
    python analysis/quick_check.py data/raw/teste

Lê <prefixo>_pub.csv e <prefixo>_sub.csv e mostra envio, entrega,
perda e latência. Serve para validar o ambiente, não é a análise final.
"""
import sys

import pandas as pd

prefix = sys.argv[1] if len(sys.argv) > 1 else "data/raw/teste"
pub = pd.read_csv(f"{prefix}_pub.csv")
sub = pd.read_csv(f"{prefix}_sub.csv")

sent = len(pub)
unique_recv = sub["seq"].nunique()
duplicates = len(sub) - unique_recv
loss_pct = 100 * (sent - unique_recv) / sent if sent else float("nan")

pub_span_s = (pub["t_pub_ns"].max() - pub["t_pub_ns"].min()) / 1e9
sub_span_s = (sub["t_recv_ns"].max() - sub["t_recv_ns"].min()) / 1e9
lat = sub["latency_ms"]

print(f"Mensagens enviadas:   {sent}")
print(f"Mensagens recebidas:  {unique_recv} (duplicadas: {duplicates})")
print(f"Perda:                {loss_pct:.2f} %")
print(f"Taxa de envio:        {sent / pub_span_s:.2f} msg/s" if pub_span_s else "")
print(f"Taxa de entrega:      {unique_recv / sub_span_s:.2f} msg/s" if sub_span_s else "")
print(f"Latência (ms): média {lat.mean():.3f} | mediana {lat.median():.3f} | "
      f"p95 {lat.quantile(0.95):.3f} | máx {lat.max():.3f}")
