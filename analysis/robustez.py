#!/usr/bin/env python3
"""Robustez das 24 comparações (plano v1.1 §6.8): Mann-Whitney em todas e Welch em todas,
Holm por família; compara as decisões com principal_testes.csv. Uso (raiz do repo): python analysis/robustez.py"""
import os
import sys, numpy as np, pandas as pd
from scipy import stats

import importlib.util
spec=importlib.util.spec_from_file_location("t",os.path.join(os.path.dirname(os.path.abspath(__file__)),"tests.py")); T=importlib.util.module_from_spec(spec); spec.loader.exec_module(T)
d=pd.read_csv("data/processed/principal_runs.csv")
orig=pd.read_csv("data/processed/principal_testes.csv")
rows=[]
for fam,s in T.FAMILIES.items():
    fr=[]
    for tr,ct in s["pairs"]:
        for c in s["conds"]:
            for m in s["metrics"]:
                a=d[(d.cenario==tr)&(d.condicao==c)][m].dropna().to_numpy()
                b=d[(d.cenario==ct)&(d.condicao==c)][m].dropna().to_numpy()
                U=stats.mannwhitneyu(a,b,alternative="two-sided")
                W=stats.ttest_ind(a,b,equal_var=False)
                fr.append(dict(familia=fam,par=f"{tr}-{ct}",cond=c,metrica=m,
                    p_mw=U.pvalue,rb=T.rank_biserial(a,b,U.statistic),p_welch=W.pvalue,
                    g=T.hedges_g(a,b),dir_med=np.sign(np.median(a)-np.median(b))==s["sign"],
                    dir_mean=np.sign(a.mean()-b.mean())==s["sign"]))
    pm=T.holm(np.array([r["p_mw"] for r in fr])); pw=T.holm(np.array([r["p_welch"] for r in fr]))
    for r,x,y in zip(fr,pm,pw):
        r["pholm_mw"]=x; r["pholm_welch"]=y
        r["rej_mw"]=bool(x<0.05 and r["dir_med"]); r["rej_welch"]=bool(y<0.05 and r["dir_mean"])
    rows+=fr
R=pd.DataFrame(rows)
R=R.merge(orig[["familia","par","cond","metrica","teste","p_holm","rejeita_H0"]],on=["familia","par","cond","metrica"])
R["muda_mw"]=R.rej_mw!=R.rejeita_H0; R["muda_welch"]=R.rej_welch!=R.rejeita_H0
pd.set_option("display.width",250)
print(R[["familia","par","cond","metrica","teste","p_holm","rejeita_H0","pholm_mw","rb","rej_mw","pholm_welch","rej_welch"]].to_string(index=False,float_format=lambda v:f"{v:.3g}"))
print("decisoes que mudam (MW em tudo):",R.muda_mw.sum()," | (Welch em tudo):",R.muda_welch.sum())
print("testes escolhidos:",orig.teste.value_counts().to_dict())
R.to_csv("data/processed/principal_robustez.csv",index=False)
# Shapiro: quantos grupos nao-normais
