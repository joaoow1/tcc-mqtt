#!/usr/bin/env python3
"""Deriva temporal das métricas primárias ao longo da coleta (análise exploratória).

Para cada célula (cenário × condição) e cada métrica primária (L50_F3 e cpu_F3),
calcula a correlação de Spearman entre o número do bloco (1–30, ordem cronológica)
e o valor da métrica, e a variação relativa da mediana entre o primeiro terço
(blocos 1–10) e o último terço (blocos 21–30) da coleta.

Não integra a análise confirmatória (plano_analise_v1.1 §6.8: sensibilidade). As
24 correlações são relatadas sem correção para comparações múltiplas; sob ausência
de deriva, espera-se cerca de 1,2 resultado com p < 0,05 apenas por acaso.

Uso:
  python analysis/deriva.py [data/processed/principal_runs.csv]
Saída:
  data/processed/principal_deriva.csv
"""
import os
import sys

import pandas as pd
from scipy import stats

ALPHA = 0.05
METRICAS = ["L50_F3", "cpu_F3"]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "data/processed/principal_runs.csv"
    d = pd.read_csv(path)
    rows = []
    for (cen, cond), g in d.groupby(["cenario", "condicao"]):
        for m in METRICAS:
            rho, p = stats.spearmanr(g["bloco"], g[m])
            t1 = g.loc[g["bloco"] <= 10, m].median()
            t3 = g.loc[g["bloco"] >= 21, m].median()
            rows.append({
                "cenario": cen, "condicao": cond, "metrica": m, "n": len(g),
                "rho_spearman": rho, "p": p, "sig": p < ALPHA,
                "mediana_terco1": t1, "mediana_terco3": t3,
                "variacao_pct": 100.0 * (t3 - t1) / t1,
            })
    res = pd.DataFrame(rows)
    out = os.path.join(os.path.dirname(path), "principal_deriva.csv")
    res.to_csv(out, index=False)
    sig = res[res["sig"]]
    print(f"{len(sig)} de {len(res)} correlações com p < {ALPHA}")
    if len(sig):
        print(sig[["cenario", "condicao", "metrica", "rho_spearman", "p", "variacao_pct"]]
              .round(4).to_string(index=False))
    print(f"maior |variação| entre terços: {res['variacao_pct'].abs().max():.1f}%")
    print("->", out)


if __name__ == "__main__":
    main()
