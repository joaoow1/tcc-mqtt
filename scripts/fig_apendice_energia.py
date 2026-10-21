import pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"font.size":10,"font.family":"DejaVu Sans","axes.grid":True,"grid.alpha":0.3,"grid.linewidth":0.5,
 "axes.axisbelow":True,"savefig.dpi":300,"savefig.bbox":"tight","axes.spines.top":False,"axes.spines.right":False})
P="data/processed/"
a=pd.read_csv(P+"cal1_por_taxa.csv"); b=pd.read_csv(P+"diag_pm_por_taxa.csv")
S=[(a,"Gerenciamento padrão (cal1, n = 10 por taxa)","#D55E00","o","-"),(b,"Energia fixa (diag_pm, n = 3 por taxa)","#0072B2","s","--")]
fig,ax=plt.subplots(1,2,figsize=(9,3.4))
for d,lab,c,m,ls in S:
    ax[0].errorbar(d.taxa_alvo,d.L50_media,yerr=d.L50_dp,color=c,marker=m,ms=6,lw=2,ls=ls,capsize=3,label=lab)
    ax[1].errorbar(d.taxa_alvo,d.cpu_media,yerr=d.cpu_dp,color=c,marker=m,ms=6,lw=2,ls=ls,capsize=3,label=lab)
for x in ax: x.set_xscale("log"); x.set_xlabel("Taxa de publicação (msg/s)")
ax[0].set_ylabel("Latência mediana L50 (ms)"); ax[1].set_ylabel("CPU do broker (% de um núcleo)")
ax[0].set_title("(a) Latência",loc="left",fontsize=10); ax[1].set_title("(b) CPU do broker",loc="left",fontsize=10)
ax[0].set_ylim(0,0.65); ax[1].set_ylim(0,11)
h,l=ax[0].get_legend_handles_labels(); fig.legend(h,l,loc="lower center",ncol=2,frameon=False,bbox_to_anchor=(0.5,-0.08))
fig.tight_layout(rect=(0,0.06,1,1)); fig.savefig(P+"figA_energia.png")
