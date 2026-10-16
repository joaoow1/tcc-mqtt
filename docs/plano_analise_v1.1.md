# Plano de análise estatística — v1.1 (pré-registro para a coleta principal)

**Projeto:** Avaliação experimental do impacto de TLS e autenticação no desempenho de um broker MQTT sob carga e ataques de flood
**Autor:** João Otávio Quevedo e Silva · **Orientador:** Prof. Marco Antonio Sandini Trentin
**Versão:** v1.1, 16/10/2026 · **Status:** revisão do assistente a partir dos pilotos `cal_atk1`/`cal_atk2`, para validação do autor antes do commit + tag `plano-analise-v1`

**O que mudou da v1 para a v1.1:** registro de desvios na §12. Em resumo: parâmetros de carga, intensidade e fases fixados pelos pilotos; verificação de manipulação corrigida (taxa lançada × completada); expectativa pré-registrada para H2 (nula, com mecanismo); decisões técnicas do autor incorporadas.

**Legenda:** [SUGESTÃO] · [DECIDIR: autor] · [PILOTO fixado] · [PENDENTE: implementação]

---

## Resumo em dez linhas

1. A unidade experimental é a **execução**, não a mensagem. Todos os testes usam um valor-resumo por execução (n = 30 por célula).
2. Fatores: segurança (s1–s4) × condição (C0 carga normal, C1 flood de CONNECT, C2 flood de PUBLISH): 12 células, 360 execuções.
3. Toda execução tem as mesmas fases, inclusive em C0: ocioso, warm-up (descartado), linha de base, ataque e pós-ataque.
4. Métricas primárias: latência mediana (L50) e CPU do broker. As outras cinco métricas são secundárias e descritivas.
5. H1 compara níveis absolutos (TLS × sem TLS). H2 e H3 comparam a **degradação dentro da execução** (fase de ataque contra linha de base).
6. Pares de comparação: H1 e H3 usam s3–s1 e s4–s2; H2 usa s2–s1 e s4–s3. Em cada par só um fator muda.
7. Teste: Shapiro-Wilk, depois t de Welch se os dois grupos forem normais, senão Mann-Whitney. Bilateral, α = 0,05.
8. Correção de Holm dentro de cada hipótese: H1 tem 12 testes, H2 tem 8 e H3 tem 4, num total de 24 testes confirmatórios.
9. O atacante opera em **malha aberta** (taxa-alvo fixa); registram-se a **taxa lançada** (dose ao broker) e a **taxa completada** (sucesso do atacante).
10. Carga normal, intensidade do ataque, fases e critério de recuperação foram **fixados pelos pilotos** e estão registrados abaixo. O plano é congelado com commit e tag antes da coleta.

---

## 1. Princípios

**1.1 Registro prévio.** Este plano é congelado antes da coleta principal por um commit e uma tag (`plano-analise-v1`), com carimbo de data verificável. Mudanças posteriores geram nova versão e entram no registro de desvios (§12).

**1.2 Unidade experimental = execução.** Mensagens da mesma execução não são independentes (pseudorreplicação). Cada execução é reduzida a um valor por métrica e por fase; os testes comparam 30 valores contra 30. **É o ponto mais importante do plano.**

**1.3 Pilotos não entram na análise confirmatória.** `cal_atk1` e `cal_atk2` serviram só para calibrar (§10).

**1.4 Confirmatório × exploratório.** Só as 24 comparações da §7 sustentam a decisão sobre H0. O resto é descritivo.

**1.5 Nenhuma execução é excluída pelo valor da métrica de resultado** (§9).

---

## 2. Fatores, níveis e células

| Fator | Níveis |
|---|---|
| Segurança | s1 sem segurança · s2 só autenticação · s3 só TLS · s4 autenticação + TLS (2×2: TLS × autenticação) |
| Condição | C0 carga normal · C1 flood de CONNECT · C2 flood de PUBLISH |

12 células × 30 repetições = **360 execuções**. **[decidido]** Três condições (recomendado na v1). TLS **1.3** nos cenários com TLS (decisão B1). **Sem `cpuset`** (decisão B2: a 1600 msg/s os clientes TLS saturam uma CPU lógica; presos a um núcleo, saturavam já na linha de base — ver §10). A contenção de CPU entre contêineres é registrada como covariável, não controlada por fixação.

---

## 3. Estrutura temporal de cada execução [PILOTO fixado]

| Fase | Duração | Conteúdo | Uso na análise |
|---|---|---|---|
| F0 ocioso | 10 s | broker sem clientes | CPU/memória em repouso (descritivo) |
| F1 warm-up (W) | **10 s** | carga legítima começa | **descartada** |
| F2 linha de base | **30 s** | só carga legítima | referência pré-ataque |
| F3 ataque | **60 s** | carga legítima + atacante (C1, C2); em C0, só carga | fase de impacto |
| F4 pós-ataque | **45 s** | atacante encerrado | tempo de recuperação |
| dreno | 5 s | fim | — |

**Justificativa pelos pilotos:**
- **W = 10 s:** a 800 msg/s os clientes conectam em ~3 s e o L50 fica plano em ~0,34 ms por toda a F1/F2 — não há transitório de warm-up. 10 s é folgado (5 s bastaria); mantido por segurança e custo desprezível.
- **F4 = 45 s:** no ataque-âncora a recuperação é quase instantânea (`L50_F4/L50_F2 ≤ 1,02` nos quatro cenários; a fila escoa em < 2 s quando o atacante para). 45 s dá margem ampla sobre < 2 s + os 5 s do critério de T_rec, e economiza ~1,5 h nas 360 execuções frente aos 60 s provisórios da v1. **[DECIDIR: autor]** elevar a 60 s se quiser margem extra para censura — desnecessário na intensidade escolhida.
- **F3 = 60 s:** mantém-se o valor da v1 (os 30 s do `cal_atk1`/`cal_atk2` foram só para a curva de intensidade). 60 s dá amostra ampla de latência e de amostras de CPU na fase de impacto.

**Custo:** ~145 s + F4 por execução (subida/descida/pausa ~35 s inclusos). Com F4 = 45 s → ~190 s × 360 ≈ **19 h** de máquina (3 noites). Atribuição de mensagens às fases: latência por `t_pub_ns`, taxa de entrega por `t_recv_ns`; os instantes de início de cada fase são gravados no `_phases.csv` (implementado).

---

## 4. Métricas: definições operacionais

Todas calculadas **por execução e por fase**.

| Métrica | Definição | Fonte | Papel |
|---|---|---|---|
| Latência | L50 (mediana) e L95 de `latency_ms` das mensagens com `t_pub` na fase; duplicatas de QoS 1 removidas por `seq` (1ª chegada) | `_sub.csv` | L50 **primária**; L95 secundária |
| CPU do broker | (`cpu_total_ns` fim − início da fase) / duração, em % de um núcleo lógico | `_res.csv` | **primária** |
| Memória | máx. de `mem_anon_bytes` na fase − média em F2 | `_res.csv` | secundária |
| Taxa de envio | PUBACKs na fase / duração (`on_publish`) | `_pub.csv` | secundária |
| Taxa de entrega | mensagens distintas recebidas na fase / duração | `_sub.csv` | secundária |
| Perda | enviadas na fase que nunca chegaram / enviadas na fase | `_pub` + `_sub` | secundária |
| Tempo de recuperação | §5 | `_sub.csv` | secundária (resiliência) |

**Degradação dentro da execução (H2 e H3):**
- ΔL = ln(L50 F3 / L50 F2). 0 = sem degradação; ln 2 ≈ 0,69 = latência dobra. Razão em log, simétrica e independente de escala.
- ΔCPU = CPU F3 − CPU F2, em pontos percentuais (diferença, não razão, porque a CPU de base pode ficar perto de zero).

**Casos-limite:** se nenhuma mensagem chegar em F3, L50 F3 é indefinida; ΔL recebe o pior valor da comparação, a execução é sinalizada e a comparação usa obrigatoriamente Mann-Whitney. (Nos pilotos a perda foi 0 e isso não ocorreu, mesmo sob DoS — a fila do QoS 1 drenou depois.)

**CPU do host:** medida exata `busy_pct` = 1 − ocioso/tempo de parede (validada em 14/10: erro ≤ 5,4 pts; o cálculo antigo do psutil errava até −56 pts a 1 ms). **Nota:** o `busy_pct` subestima a ocupação em ~4–5 pts de forma consistente (viés negativo) — declarar em Materiais e Métodos.

---

## 5. Tempo de recuperação: critério operacional [PILOTO fixado]

1. F2 e F4 divididas em janelas de **w = 1 s** (a 800 msg/s, ~800 mensagens por janela — amostra de sobra).
2. Referências: L_ref = mediana das medianas por janela em F2; E_ref = entrega média por janela em F2.
3. Janela "normal" quando L50 ≤ **(1 + 0,15)**·L_ref **e** entrega ≥ **(1 − 0,10)**·E_ref.
4. **T_rec** = tempo do fim de F3 até o início da 1ª sequência de **N = 5** janelas normais consecutivas. Se a 1ª janela de F4 já abre a sequência, T_rec = 0.
5. Sem sequência até o fim de F4 → execução **censurada** (T_rec > F4). Broker caído → censurada e contada como indisponibilidade.

**Calibração (sem usar dados com ataque):** aplicado às 8 execuções-piloto de C0 (carga 800). O jitter natural do L50 por janela nunca passou de 1,048× L_ref (p99 = 1,039) e a entrega ≥ 0,999. Os limiares X = 0,15 e Y = 0,10 ficam ~3× acima do jitter observado: **zero falso alarme** (8/8 com T_rec = 0) com margem. N = 5 exige 5 s de estabilidade, evitando declarar recuperação num vale transitório.

**[ANÁLISE] Expectativa pré-registrada:** na intensidade-âncora (§10) o broker não colapsa (CPU ≤ 78%, exceto DoS fora do âncora), e nos pilotos a recuperação foi < 2 s nos quatro cenários. Portanto **T_rec tende a ~0 na maioria das células** — resiliência alta porque, a uma intensidade que o atacante sustenta, o broker se recupera rápido. É resultado válido e de baixa discriminação; o texto deve dizê-lo e tratar T_rec como descritivo.

**Análise:** proporção de censuradas por célula; comparação por Mann-Whitney atribuindo o valor máximo às censuradas. Se a censura passar de ~20% em alguma célula, acrescentar Kaplan-Meier (exploratório).

---

## 6. Procedimento de teste e regra de decisão

1. **Normalidade:** Shapiro-Wilk em cada grupo (α = 0,05).
2. Dois grupos normais → **t de Welch** (`ttest_ind(equal_var=False)`); senão **Mann-Whitney U**.
3. **Bilateral, α = 0,05.** **[DECIDIR: autor]** As hipóteses têm direção; um teste unilateral daria mais poder, mas é mais questionável pela banca. Recomendação: manter bilateral. Se adotar unilateral, tem de ficar fixado aqui antes da coleta.
4. **Holm-Bonferroni dentro de cada família** (H1: 12, H2: 8, H3: 4), implementado à mão.
5. **Decisão por comparação:** rejeita-se H0 quando p ajustado < 0,05 **e** a diferença está na direção prevista. Diferença significativa na direção oposta é relatada como evidência contrária.
6. **Tamanho de efeito:** g de Hedges com IC 95% (quando t); correlação rank-bisserial (quando Mann-Whitney).
7. **Diferença em unidades físicas** (ms, pts % de CPU), IC 95% por bootstrap (10.000 reamostragens, percentil, semente fixa).
8. **Robustez [SUGESTÃO]:** rodar também Mann-Whitney em todas as comparações (apêndice); se alguma decisão mudar, discutir.

**Poder (n = 30/grupo):** d mínimo detectável ≈ 0,74 sem correção; ≈ 0,89 (H3), 0,96 (H2), 0,99 (H1) no 1º passo do Holm (80% de poder). A confirmar com o desvio entre execuções da coleta real.

---

## 7. Operacionalização das hipóteses (confirmatória)

### H1 — custo do TLS
- **H0:** TLS não altera latência nem CPU do broker. **H1:** TLS aumenta ambas.
- **Pares:** s3×s1 e s4×s2. **Métricas:** L50 e CPU (nível absoluto). **Janelas:** C0 em F2–F4; C1/C2 em F3. **Família: 12 testes.**
- **Pilotos:** custo em regime (C0) modesto (+4 a +7,5 pts de CPU do broker, +0,06 ms de L50); em C1 sob ataque, s3 satura e s1 não → sinal forte. Veredito por métrica e condição.

### H2 — efeito protetor da autenticação
- **H0:** a autenticação não altera a degradação do flood. **H1:** reduz.
- **Pares:** s2×s1 (sem TLS) e s4×s3 (com TLS). **Condições:** C1 e C2. **Métricas:** ΔL e ΔCPU. **Família: 8 testes.**
- **[ANÁLISE] Expectativa pré-registrada (pilotos):** **H0 provavelmente não será rejeitada** nos dois sub-casos. Sem TLS (s2≈s1): recusar um CONNECT custa o mesmo que aceitá-lo, e a intensidade sustentável não estressa o broker sem segurança. Com TLS (s4≈s3): a autenticação é verificada **depois** do handshake, que é o custo dominante — a rejeição chega tarde. É resultado válido e explicável; manter as 8 comparações e reportar o nulo com IC e tamanho de efeito.
- **[decidido] Credenciais do atacante:** usuário inválido (recusa pós-handshake em s4, pós-CONNECT em s2), em malha aberta à taxa-alvo. Confirmado no `cal_atk2`: 0 `connected`, tudo `refused`.

### H3 — sensibilidade do handshake
- **H0:** TLS não altera a degradação do flood de CONNECT. **H1:** com TLS, a degradação é maior.
- **Pares:** s3×s1 e s4×s2, **só em C1**. **Métricas:** ΔL e ΔCPU. **Família: 4 testes.** Exploratório: o mesmo em C2.
- **Pilotos:** fortemente indicada — a 200/s em C1, s1 fica em ΔL ≈ 0,15 (CPU 12%) e s3 em ΔL ≈ 1,5 (CPU 73%). **Requisito crítico (vale também para H2): atacante em malha aberta** (taxa-alvo fixa, sem esperar a tentativa anterior).

### Quadro-resumo
| Família | Pares | Condições | Métricas | Testes |
|---|---|---|---|---|
| H1 | s3–s1, s4–s2 | C0, C1, C2 | L50, CPU (nível) | 12 |
| H2 | s2–s1, s4–s3 | C1, C2 | ΔL, ΔCPU | 8 |
| H3 | s3–s1, s4–s2 | C1 | ΔL, ΔCPU | 4 |
| **Total** | | | | **24** |

Primárias = L50 e CPU (e suas Δ); as demais métricas, secundárias.

---

## 8. Verificações de manipulação e de validade [PILOTO fixado]

| Verificação | Critério | Se falhar |
|---|---|---|
| **Taxa lançada do atacante** (`connected+refused+error`)/s — dose ao broker | ≥ 95% da taxa-alvo | Sinalizar; se sistemático, o atacante não entregou a dose pretendida |
| **Taxa completada** (`connected+refused`)/s — sucesso do atacante | descritiva | Baixa sob TLS é **resultado** (o broker não dá conta), não descarte |
| CPU do host (`busy_pct`, 1 Hz) | média em F3 < 90% | Sinalizar; degradação pode vir da máquina |
| Governor / alimentação | `performance` / na tomada | Repetir a execução |
| Energia fixa | freq. mín. = máx., repouso profundo bloqueado; prova no `_meta.json` | Repetir (STRICT recusa) |
| Digests das imagens | iguais aos fixados | Repetir |

**Correção da v1 [importante]:** a v1 usava `razão = (connected+refused)/alvo` e tratava razão < 0,95 como "atacante saturou → ameaça à validade". Sob TLS isso engana: no `cal_atk1`, s3/C1 a 400/s, o atacante lança ~346/s mas só ~71/s completam (muitos `error`); o broker faz handshake em todas e satura (94% CPU, DoS), com razão marcando 0,18. A **dose ao broker é a taxa lançada**. O `summarize_runs.py` grava as duas taxas; a verificação de manipulação usa a lançada.

**Logging do broker:** **`connection_messages false`** e `log_type` reduzido nas execuções de medição dos quatro cenários (o log completo do `cal_atk1` chegou a 209 MB e inflou a CPU de broker e `dockerd` sob flood). Log completo só nas execuções de validação.

---

## 9. Exclusão e repetição

- **Repetir** (reposição ao fim do bloco) por falha técnica não causada pelo tratamento: erro de script, coletor sem amostras, cliente legítimo que não sobe em C0, digest/governor divergente.
- **Não é falha:** broker cair/travar/recusar clientes legítimos sob ataque. **Isso é resultado** (indisponibilidade; T_rec censurado; métricas da fase com o que houver).
- **Nunca excluir pelo valor** de uma métrica de resultado. Toda exclusão é registrada e relatada (planejadas, executadas, repetidas, analisadas).

---

## 10. Calibração por pilotos — CONCLUÍDA

Fonte: `cal_atk1` (s1, s3; 127 execuções) e `cal_atk2` (s2, s4; 23 execuções), 16/10/2026. Detalhe em `cal_atk1_resultados.md`.

- **Carga normal = 800 msg/s** [decidido]. A 1600 os clientes TLS saturam um núcleo (99%) já em repouso e viram confundidor; o host estoura 90% sob ataque. A 800, clientes a 56% e host ≤ 77%. CPU do broker em base 6–10% (acima do ruído ~0,5%). **[DECIDIR: autor]** nº de publicadores que compõem os 800 msg/s.
- **Intensidade-âncora = 200 tentativas/s**, única para os quatro cenários [decidido]. Maior taxa que mantém o atacante sustentado (razão ≈ 1,0) em s1–s4 com host < 90%, e produz degradação graduada sob TLS. A ≥ 400/s o atacante satura sob TLS (limitação do atacante de host único — declarar). Mantém a comparabilidade do 2×2.
- **Fases:** W = 10 s, F2 = 30 s, F3 = 60 s, F4 = 45 s (§3).
- **T_rec:** w = 1 s, X = 0,15, Y = 0,10, N = 5 (§5).
- **Sem `cpuset`** (B2); **TLS 1.3** (B1); `set_tcp_nodelay true` (D1, diagnóstico de 08/10: o handshake de 46 ms era o algoritmo de Nagle, não custo do TLS); **`SSLContext` único** no atacante, sem retomada de sessão (D2; confirmado `retomadas = 0`).

**Amostra:** manter n = 30. Recalcular a diferença mínima detectável com o desvio entre execuções medido nos primeiros blocos reais; se maior que o relevante, aumentar n **antes** da coleta. Nunca parar quando "der significativo".

---

## 11. Randomização e ordem

- **30 blocos**, cada um com as 12 células em ordem sorteada; semente e lista no repositório.
- Pausa entre execuções ~10 s, além do `docker compose down` por execução.
- O lote (`scripts/lote.sh`) lê a lista e **retoma do ponto exato** se interrompido; execuções com `_meta.json` são puladas, as com falha vão para `data/raw/falhas/`.
- **Sensibilidade:** gráfico de cada métrica primária pela ordem de execução (deriva térmica/temporal).

---

## 12. Saídas e registro de desvios

**`runs.csv`** (via `analysis/summarize_runs.py`): uma linha por execução — `run_id`, bloco, ordem, cenário, condição, metadados, métricas por fase, taxa lançada e completada, indicadores de validade. Todos os testes partem dela.
**Tabela por hipótese** (via `analysis/tests.py`): n; mediana (IIQ) ou média (DP) por grupo; teste; estatística; p; p ajustado (Holm); tamanho de efeito (IC 95%); diferença física (IC 95%); decisão.
**Figuras:** boxplots por cenário em C0; séries temporais médias (IC 95% entre execuções) de L50 e entrega em C1/C2, fases sombreadas; ΔL e ΔCPU por cenário e condição; métricas primárias pela ordem de execução.

**Registro de desvios (v1 → v1.1):**

| Data | O que mudou | Motivo | Antes de ver dados principais? |
|---|---|---|---|
| 16/10 | Carga normal fixada em 800 msg/s | CPU dos clientes/host nos pilotos | Sim |
| 16/10 | Intensidade-âncora 200/s, única | Teto de sustentação do atacante sob TLS | Sim |
| 16/10 | F4 provisório 60 s → 45 s | Recuperação < 2 s no âncora | Sim |
| 16/10 | Verificação de manipulação: taxa lançada × completada | Handshake pago em tentativas não completadas sob TLS | Sim |
| 16/10 | `connection_messages false` na medição | Log de 209 MB inflou CPU | Sim |
| 16/10 | Expectativa H2 nula registrada | Mecanismo observado nos pilotos | Sim |
| 16/10 | cpuset descartado; TLS 1.3; Nagle off; SSLContext único | Decisões B1/B2/D1/D2 | Sim |

---

## 13. Decisões ainda abertas [DECIDIR: autor]

1. Teste bilateral (recomendado) ou unilateral.
2. Nº de publicadores que compõem os 800 msg/s (um rápido vs. vários moderados — vários são mais realistas para IoT e geram mais sessões TLS).
3. F4 = 45 s (recomendado) ou 60 s.
4. Datas finais de entrega do texto e da defesa (fora do corpo do texto).
