# TCC MQTT — Estado do projeto e registro de trabalho

**Atualizado em:** 29/09/2026, fim do dia 2 de execução (dia 1: 23/09/2026)
**Autor:** João Otávio Quevedo e Silva — Bacharelado em Ciência da Computação, UPF
**Orientador:** Prof. Marco Antonio Sandini Trentin
**Avaliador da proposta:** Prof. Marcelo Trindade Rebonatto
**Repositório:** https://github.com/joaoow1/tcc-mqtt (privado)

---

## 0. Como usar este documento

Este arquivo resume o que foi feito, decidido e medido na conversa anterior, para que o trabalho continue em um novo chat sem perda de contexto. Ele contém apenas dados realmente medidos. Parâmetros provisórios, diagnósticos ainda não confirmados e decisões pendentes estão marcados como tal.

Ao abrir o novo chat, anexe este arquivo. Os arquivos da proposta que estão no conhecimento do projeto são **versões antigas**; a versão final revisada (`.tex` e PDF) está com o autor e deve ser anexada quando o trabalho for de escrita. Para trabalho de código, anexe os arquivos atuais do repositório que forem relevantes.

**Por onde começar na próxima sessão:** seção 14 (registro do dia 2), depois seção 8 (próximos passos) e seção 9 (decisões pendentes, várias para levar ao orientador).

**Acesso ao repositório:** a partir do dia 2, o assistente lê e grava arquivos diretamente em `~/tcc-mqtt` (pasta conectada no app do Claude, que roda na própria máquina do experimento). Não há shell remoto: os comandos continuam sendo executados pelo autor.

---

## 1. Identificação e escopo aprovado

**Título:** Avaliação experimental do impacto de TLS e autenticação no desempenho de um broker MQTT sob carga e ataques de flood.

**Objetivo geral:** avaliar experimentalmente o impacto da autenticação e do uso de TLS no desempenho e na resiliência de um broker MQTT sob diferentes condições de carga e de ataque.

**Desenho experimental:** quatro cenários de segurança — (i) sem segurança, (ii) somente autenticação, (iii) somente TLS, (iv) autenticação + TLS — cruzados com duas condições de carga — carga normal e ataque de inundação (flood de conexões e de publicações).

**Sete métricas:** latência das mensagens, uso de CPU, consumo de memória, taxa de envio, taxa de entrega, perda de mensagens e tempo de recuperação do serviço (intervalo até latência e taxa de entrega voltarem aos níveis pré-ataque).

**Hipóteses (formato H0/H1 na proposta):**

| Hipótese | H1 (alternativa) |
|---|---|
| H1 — custo do TLS | TLS aumenta significativamente latência e CPU do broker, sob carga normal e sob ataque |
| H2 — efeito protetor da autenticação | autenticação reduz significativamente o impacto de floods de clientes não autenticados, por rejeição precoce de conexões |
| H3 — sensibilidade do handshake | o custo do handshake TLS torna o broker significativamente mais sensível a floods baseados em estabelecimento de conexões |

**Análise estatística prevista:** no mínimo 30 repetições por combinação cenário × condição (ajustável após pilotos), média e desvio-padrão, intervalos de confiança, Shapiro-Wilk, teste t de Student ou Mann-Whitney, tamanho de efeito.

**Limitações declaradas (não alterar sem pedido explícito):** um único broker (Mosquitto); um único vetor de ataque (flood; SlowITe e outros fora do escopo); ambiente local e controlado com clientes simulados; apenas usuário/senha e TLS com autenticação de servidor (ACLs, mTLS e autorização externa fora do escopo); o trabalho quantifica o comportamento sob ataque e não propõe contramedidas nem detecção/mitigação.

**Referências já usadas (reais; manter):** Banks et al. (2019) — especificação MQTT 5.0 OASIS; Light (2017) — Mosquitto, JOSS; Nguyen (2026) — análise comparativa de brokers MQTT sob DoS; Patel e Gamess (2024) — resiliência do Mosquitto em Raspberry Pi sob DDoS, LANC '24; Petridou (2025) — MQTT com TLS em dispositivos IoT para V2X, Applied Sciences; Vaccari, Aiello e Cambiaso (2020) — SlowITe, Sensors; Vaccari et al. (2020) — MQTTset, Sensors; Wazlawick (2020) — metodologia de pesquisa. Qualquer referência nova precisa ter autor, ano, veículo e DOI confirmados por busca antes de ser citada.

---

## 2. Proposta: histórico e estado final

### 2.1 Evolução do tema

A primeira versão propunha "desenvolver e analisar uma solução IoT com MQTT" voltada a automação residencial. O avaliador considerou a proposta ampla demais e vaga, e pediu uso do modelo da disciplina. A segunda versão virou uma revisão sistemática ("Segurança no protocolo MQTT em cenários IoT: uma revisão sistemática de vulnerabilidades e contramedidas"). O avaliador respondeu que um TCC de Ciência da Computação não pode se restringir a revisão de literatura, que havia objetivos específicos demais e perguntou onde seriam aplicados autenticação, TLS e controle de acesso. A terceira versão, atual, é o estudo experimental descrito na seção 1. A revisão da versão 2 foi aproveitada como base da fundamentação.

### 2.2 Ajustes feitos na proposta nesta conversa

Removido "[Opcional]" do título da seção de hipóteses; hipóteses reescritas como pares H0/H1. O tempo de recuperação foi incluído como sétima métrica em todo o documento (resumo, objetivos específicos, validação e tabela), porque a revisão já o citava como relevante e ele não aparecia na lista de métricas. Foram criadas as seções Resultados Esperados e Limitações do Trabalho, recomendadas nos slides da disciplina. A validação passou a prever testes de hipótese (t de Student ou Mann-Whitney) ligados à seção de hipóteses, e "validação da solução" virou "validação dos resultados".

A pedido do avaliador, a tabela comparativa (com a linha "Esta proposta") e o parágrafo de contribuição saíram da seção 3.2 (Trabalhos Relacionados), que passou a descrever só o estado da arte e a lacuna. Ambos foram para a nova seção 4.1 "Contribuição do trabalho", com a tabela renomeada "Posicionamento da proposta frente aos trabalhos relacionados".

Na última rodada, o avaliador fez quatro observações, todas atendidas:

| Observação do avaliador | Como foi atendida |
|---|---|
| "Ferramentas de instrumentação do sistema operacional" — quais? | Nomeadas: `docker stats` e cAdvisor (cgroups do Linux), com `psutil` opcional |
| Seção 4.3 só com itens numerados; referenciar inspirações | Parágrafo introdutório ligando cenários a Petridou (2025), estratégia de ataque a Nguyen (2026), parâmetros de carga e ataque a Patel e Gamess (2024) e vetor de inundação a Vaccari, Aiello e Cambiaso (2020); parágrafo final explicitando variáveis independentes e dependentes |
| "Múltiplas repetições" — quantas? | No mínimo 30 por combinação, ajustável após pilotos |
| Cronograma: em geral 4 meses; muitas atividades em julho; dezembro só defesa; execução dos experimentos com tempo demais | Cronograma refeito; por pedido do autor ficou Ago–Dez (5 meses); as duas linhas de execução viraram uma só (Out–Nov); dezembro só com fim da análise, revisão e defesa |

**Status:** proposta ajustada e enviada. Segundo as instruções do projeto escritas pelo autor, aprovada.

### 2.3 Estrutura final da proposta

1 Resumo · 2 Motivação e Objetivos (2.1 Motivação, 2.2 Objetivo geral, 2.3 Objetivos específicos — 6 itens, 2.4 Hipóteses) · 3 Revisão de Literatura (3.1 Fundamentação: MQTT; segurança com autenticação e TLS; DoS e inundação; métricas — 3.2 Trabalhos relacionados, sem tabela) · 4 Materiais e Métodos (4.1 Contribuição com Tabela 1, 4.2 Ferramentas, 4.3 Metodologia, 4.4 Validação, 4.5 Resultados esperados, 4.6 Limitações, 4.7 Cronograma) · Referências (8).

### 2.4 Onde a execução já diverge do texto da proposta (a monografia deve refletir o que foi feito)

A proposta cita o cAdvisor, que não será usado nas medições (seção 5). A coleta de CPU e memória é feita pela API do Docker, a mesma fonte do `docker stats`. O `psutil` foi instalado, mas ainda não é usado (há uma sugestão de uso na seção 9). As especificações de hardware, antes "a detalhar", agora são conhecidas (seção 3). O cronograma previa início em agosto e a execução começou em 23/09; o cronograma sai do corpo da monografia, mas o atraso afeta o prazo (seção 12). Na Tabela 1, "Esta proposta" vira "Este trabalho".

---

## 3. Ambiente de execução

### 3.1 Hardware

| Item | Valor | Observação |
|---|---|---|
| Máquina | Notebook Samsung (hostname 340XAA-350XAA-550XAA) | |
| CPU | Intel Core i3-7020U @ 2,30 GHz, 2 núcleos físicos / 4 lógicos (2 threads por núcleo) | Confirmado com `lscpu` no dia 2. Topologia (`lscpu -e`): CPUs lógicas 0 e 2 = núcleo físico 0; CPUs 1 e 3 = núcleo físico 1. Sem Turbo Boost (MAXMHZ = 2300). Frequência mínima de 400 MHz e ~800 MHz em repouso: há escalonamento de frequência ativo (ver seção 9, item 12). Suporte a AES-NI confirmado (flag `aes`) |
| RAM | 16 GB | informado pelo autor |
| Disco | SSD 240 GB dedicado ao Ubuntu (~205 GB livres) | O Windows está em outro disco, fisicamente separado; não há dual boot |
| GPU dedicada | não | irrelevante: nada no experimento usa GPU |

### 3.2 Software e versões (lidas dos logs)

| Componente | Versão |
|---|---|
| Sistema operacional | Ubuntu 26.04 LTS (resolute), kernel 7.0.0-34-generic (instalado no dia 1) |
| Docker Engine | 29.8.1 (docker-ce), containerd 2.3.5, buildx 0.37.1 |
| Docker Compose (plugin) | 5.5.1 |
| Python do host (venv `~/tcc-mqtt/.venv`) | 3.14.4 |
| Bibliotecas Python do host | paho-mqtt 2.1.0, pandas 3.0.6, numpy 2.5.3, scipy 1.18.1, matplotlib 3.11.2, psutil 7.2.2, docker (SDK) 7.2.0 |
| Broker | Mosquitto **2.1.2**, imagem `eclipse-mosquitto@sha256:38c0da4f2ef84284d47b3b3eeea1cb3bdeabe81ee10caf0cd5c5ff61ee3ea408` (fixada por digest) |
| Imagem dos clientes | `python:3.12-slim` com paho-mqtt 2.1.0. **A tag mudou entre os dias 1 e 2:** dia 1 `sha256:2f17fc04…`; dia 2 o build resolveu `sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4…`. Fixar por digest no Dockerfile (seção 7.6) |
| TLS negociado (s3, s4) | TLSv1.3, suíte `TLS_AES_256_GCM_SHA384` (log do broker e dos clientes, dia 2) |
| Protocolo MQTT | 3.1.1 (o log do broker 2.1.2 mostra `p4`, nível de protocolo 4) |
| Clientes Mosquitto no host | mosquitto-clients 2.0.22 (não inclui `mosquitto_passwd`) |
| OpenSSL | 3.5.5 |
| Git / GitHub CLI | git 2.53.0 / gh 2.46.0 |

`ambiente.txt` e `requirements.txt` (pip freeze do host) estão na raiz do repositório. O conteúdo do `ambiente.txt` não foi conferido na conversa. Regenerá-lo ao final, com as versões definitivas.

### 3.3 Repositório e Git

Identidade Git: `João Otávio Quevedo e Silva` / `170375710+joaoow1@users.noreply.github.com`. Ramo `main`, remoto `origin` via `gh auth` (HTTPS).

Commits já enviados: (1) `5b05550` "Esqueleto do ambiente: cenário (i) sem segurança"; (2) coletor de recursos, `run_once.sh`, `quick_check.py` atualizado e Mosquitto fixado por digest. O segundo foi inferido pelo `git status` (esses arquivos não aparecem como modificados e o ramo estava sincronizado com o remoto).

**Não commitado ao fim do dia 1** (o `git add` falhou por causa do `passwd`, seção 7.4): `.gitignore`, `clients/publisher.py`, `clients/subscriber.py`, `docker-compose.yml` (versão de quatro cenários), `broker/config/s2-auth/`, `s3-tls/`, `s4-auth-tls/`, `scripts/gen_certs.sh`, `scripts/run_scenario.sh`. **Dia 2:** o `passwd` passou a ter dono `joao`, e o commit desse trabalho mais as correções do dia 2 foi passado ao autor no fim da sessão — **confirmar com `git log` se foi feito**. `.gitignore` já contém `broker/config/passwd`, `certs/*.key` e `data/`; `certs/ca.crt` e `certs/server.crt` (públicos) entram no commit.

---

## 4. Projeto: estrutura e funcionamento

```
tcc-mqtt/
├── .gitignore              # ignora .venv/, data/, certs/*.key, certs/*.srl (passwd: adicionar)
├── ambiente.txt            # versões e hardware
├── requirements.txt        # pip freeze do .venv do host
├── docker-compose.yml      # broker + subscriber + publisher; cenário por variáveis de ambiente
├── analysis/quick_check.py # resumo de uma execução (não é a análise estatística final)
├── broker/config/
│   ├── passwd              # gerado; NÃO versionar (seção 7.4)
│   ├── s1-sem-seguranca/mosquitto.conf
│   ├── s2-auth/mosquitto.conf
│   ├── s3-tls/mosquitto.conf
│   └── s4-auth-tls/mosquitto.conf
├── certs/                  # a gerar: ca.crt, ca.key, server.crt, server.key (seção 7.2)
├── clients/
│   ├── Dockerfile          # python:3.12-slim + paho-mqtt==2.1.0
│   ├── requirements.txt
│   ├── publisher.py
│   └── subscriber.py
├── monitor/collect_stats.py  # CPU e memória do broker via API do Docker (roda no host)
├── scripts/
│   ├── run_once.sh         # execução completa, só cenário (i) (legado)
│   ├── run_scenario.sh     # execução completa, cenários s1..s4 (tem bug, seção 7.5)
│   └── gen_certs.sh        # CA + certificado do servidor RSA 2048 (tem bug, seção 7.2)
└── data/raw/               # CSVs de saída; NÃO versionado (fazer backup externo)
```

### 4.1 Uma execução

`run_scenario.sh <s1|s2|s3|s4> <RUN_ID>` (reescrito no dia 2) exporta as variáveis do cenário, confere pré-requisitos (certificados legíveis para TLS, `passwd` legível para autenticação), derruba restos de execuções anteriores, sobe os três contêineres, inicia o coletor no host, espera assinante e publicador com `docker wait` (funciona mesmo com contêiner já encerrado) e confere os códigos de saída. Em caso de falha, mostra os logs dos três contêineres, move os CSVs da execução para `data/raw/falhas/` e sai com código 1. A limpeza (coletor + `docker compose down --remove-orphans`) está num `trap EXIT`, então ocorre em sucesso, falha ou Ctrl+C. Recusa-se a rodar se já existir qualquer `data/raw/<RUN_ID>_*.csv`. `run_once.sh` virou um atalho para `run_scenario.sh s1`. Cada execução gera `<RUN_ID>_pub.csv` (seq, t_pub_ns, rc), `<RUN_ID>_sub.csv` (seq, t_pub_ns, t_recv_ns, latency_ms) e `<RUN_ID>_res.csv` (t_ns, cpu_pct, cpu_total_ns, mem_bytes, n_cpus). Convenção de nomes em uso: `testeNN` para testes e `piloto_sX_NN` para pilotos.

### 4.2 Clientes

paho-mqtt 2.x com `CallbackAPIVersion.VERSION2` (tutoriais da versão 1.x não funcionam sem ajuste); MQTT 3.1.1. O publicador envia a uma taxa fixa (controle com `perf_counter`), após `START_DELAY`, com payload JSON `{seq, t_pub_ns, pad}` preenchido até aproximadamente `PAYLOAD_SIZE` bytes (varia alguns bytes com o número de dígitos de `seq`). O assinante assina no `on_connect`, registra `time.time_ns()` na chegada, guarda tudo em memória e grava o CSV só ao final, para que a escrita em disco não interfira nas medições. Ambos tentam conectar por até 30 s. Com `USE_AUTH=1` usam `username_pw_set`; com `USE_TLS=1` usam `tls_set(ca_certs=/certs/ca.crt)`, com verificação do nome do servidor. Client IDs fixos: `pub-1` e `sub-1`.

Desde o dia 2: ambos imprimem no `on_connect` a versão e a suíte TLS negociadas e, se não conseguirem conectar, o último erro (`ssl.SSLError` é subclasse de `OSError` e antes era descartado). O assinante sai com código 2 se nenhuma conexão foi aceita (ex.: senha errada; antes saía com 0 e CSV vazio), 3 se nenhuma mensagem chegou, e avisa se houve reconexão. O Dockerfile copia os scripts com `COPY --chmod=644`.

**Taxa de envio (pendente):** o `rc` gravado no `_pub.csv` só indica que a mensagem entrou na fila do cliente Paho, não que foi enviada ou confirmada. Para a taxa de envio, registrar o PUBACK via `on_publish` (QoS 1).

**Latência:** todos os contêineres usam o relógio do mesmo kernel, então o timestamp no payload mede a latência fim a fim sem necessidade de sincronizar relógios.

### 4.3 Coletor de recursos

`monitor/collect_stats.py` roda no host, com o `.venv`, e lê o fluxo de estatísticas da API do Docker (`docker.from_env(version="auto")`), cerca de uma amostra por segundo. O `cpu_pct` segue a convenção do `docker stats`: 100% equivale a um núcleo lógico, com máximo de 400% nesta máquina. `cpu_total_ns` é a CPU acumulada do contêiner, útil para calcular CPU-segundos por fase. `mem_bytes` é o uso menos o cache inativo, mesmo cálculo do `docker stats` em cgroup v2. O instante `t_ns` usa o relógio do host, alinhado aos timestamps das mensagens. O CSV é gravado a cada amostra, e o processo encerra com SIGINT ou SIGTERM.

### 4.4 Cenários de segurança

| Cenário | CONF_DIR | Porta | Broker | Clientes |
|---|---|---|---|---|
| s1 | s1-sem-seguranca | 1883 | `allow_anonymous true` | sem TLS, sem senha |
| s2 | s2-auth | 1883 | `allow_anonymous false` + `password_file` | com senha |
| s3 | s3-tls | 8883 | `allow_anonymous true` + cafile/certfile/keyfile + `tls_version tlsv1.2` | TLS |
| s4 | s4-auth-tls | 8883 | s2 + s3 | TLS + senha |

Todos os cenários usam `persistence false` e `log_dest stdout`. O `docker-compose.yml` monta `passwd` e `certs/` no broker nos quatro cenários (sem efeito em s1), em modo somente leitura.

**Usuário do broker (dia 2):** o serviço `broker` roda com `user: "1000:1000"` (UID/GID do `joao`), em vez de iniciar como root e reduzir privilégios para `mosquitto` (UID 1883). O log confirma `Info: running mosquitto as user id: 1000`. Com isso, `server.key`, `ca.key` e `passwd` ficam com modo 600 e dono `joao`: o broker lê, a chave não fica pública e o Git não precisa de sudo. As portas 1883 e 8883 não exigem root. Não há efeito esperado sobre desempenho; declarar em Materiais e Métodos.

**`tls_version tlsv1.2` define a versão MÍNIMA** (confirmado no `mosquitto.conf(5)`): a configuração aceita 1.2 e 1.3, e o handshake negocia TLS 1.3. **No Mosquitto 2.1, `password_file` está obsoleto** em favor do plugin password-file (remoção prevista na 3.0); continua funcionando (log: `Plugin builtin-security has registered to receive 'basic-auth' events`).

**Credenciais de teste:** usuário `tcc_user`, senha `senha_tcc_2026`, definidos no compose. **Certificados (`gen_certs.sh`):** CA própria e certificado de servidor, ambos RSA 2048, validade de 825 dias, SHA-256, servidor com CN=`broker` e SAN `DNS:broker` (nome do serviço no compose).

**Teste feito no ambiente do assistente**, com Mosquitto 2.0.18 local e fora do Docker, para o cenário (iv): CA e senha corretas publicam; senha errada é recusada com "not authorised" depois do TLS; sem CA ou com nome de host divergente do SAN, a conexão falha no TLS. **Nos contêineres da máquina do autor, s2, s3 e s4 não funcionaram no dia 1; no dia 2, após as correções da seção 7, os quatro cenários rodaram com 300/300** (seção 6). No dia 2, o `gen_certs.sh` passou a incluir as extensões X.509 completas (CA: `basicConstraints CA:TRUE`, `keyUsage keyCertSign`; servidor: `CA:FALSE`, `digitalSignature, keyEncipherment`, `extendedKeyUsage serverAuth`, SKI/AKI), a deixar as chaves com modo 600, a conferir a cadeia com `openssl verify` e a recusar sobrescrever certificados existentes sem `FORCE=1`. Certificados gerados em 29/09/2026.

### 4.5 Comandos do dia a dia

```bash
cd ~/tcc-mqtt && source .venv/bin/activate
./scripts/run_scenario.sh s1 piloto_s1_02          # um cenário por vez
python analysis/quick_check.py data/raw/piloto_s1_02
docker compose logs broker                          # diagnóstico
git add . && git commit -m "..." && git push
```

---

## 5. Decisões metodológicas já tomadas

| Decisão | Justificativa | Status |
|---|---|---|
| Ubuntu nativo em SSD dedicado (não WSL) | Docker no Windows adiciona uma camada de virtualização que contamina CPU e memória | feito |
| Broker, clientes e (futuro) atacante em contêineres Docker numa única máquina | escopo aprovado | feito |
| cAdvisor **não** roda durante as medições | Lê a mesma fonte (cgroups) que a API do Docker, sem informação adicional, e soma carga numa CPU de 2 núcleos físicos. Seu custo seria igual nos quatro cenários, então o argumento não é invalidação, e sim carga extra sem ganho | decidido pelo autor |
| CPU e memória pela API do Docker (~1 Hz) | mesma fonte do `docker stats`; coerente com a proposta | feito |
| Latência por timestamp no payload | mesmo relógio do kernel para todos os contêineres | feito |
| Imagem do broker fixada por digest (Mosquitto 2.1.2) | digest é imutável; tag pode ser reapontada | feito |
| Chaves TLS RSA 2048 | configuração mais difundida; declarar que ECDSA reduziria o custo do handshake | decidido pelo autor |
| MQTT 3.1.1 nos clientes | versão mais difundida e usada na maioria dos trabalhos relacionados | decidido pelo autor |
| TLS com autenticação só do servidor, CA própria | escopo aprovado (mTLS fora) | feito |
| `persistence false` | cada execução começa limpa | feito |
| Broker roda como UID 1000 (`user: "1000:1000"`) | lê chave e `passwd` com modo 600 sem tornar a chave pública; sem sudo no Git | feito (dia 2) |
| TLS: versão mínima 1.2, negocia 1.3 (`TLS_AES_256_GCM_SHA384`) | configuração atual; decisão final pendente (seção 9, item 1) | observado (dia 2) |
| No mínimo 30 repetições por combinação | proposta | a aplicar |
| Carga provisória: 1 publicador, 1 assinante, 10 msg/s, 30 s, QoS 1, ~128 B | só para validar o ambiente | **provisório**; carga leve demais (seção 6) |

---

## 6. Resultados obtidos até agora (dados reais, carga provisória de 10 msg/s; dia 1: s1; dia 2: s1–s4)

| Execução | Env./Rec. | Perda | Taxa env./entr. (msg/s) | Latência ms: média / mediana / p95 / máx | CPU broker ocioso / carga (média) | Memória ocioso / carga |
|---|---|---|---|---|---|---|
| teste | 300/300 | 0% | 10,03 / 10,03 | 1,235 / 1,312 / 1,625 / 4,302 | — | — |
| teste02 | 300/300 | 0% | 10,03 / 10,03 | 1,289 / 1,370 / 1,610 / 3,298 | 0,02% / 0,41% (máx 0,52%) | 2,39 / 2,98 MiB |
| teste03 | 300/300 | 0% | 10,03 / 10,03 | 1,220 / 1,327 / 1,465 / 2,296 | 0,04% / 0,42% (máx 0,56%) | 2,39 / 2,97 MiB |
| piloto_s1_01 | 300/300 | 0% | 10,03 / 10,03 | 1,289 / 1,302 / 1,458 / 3,032 | 0,07% / 0,49% (máx 0,61%) | 2,39 / 2,98 MiB |

Observações: o `teste02` teve 670 amostras de recursos por causa do travamento do coletor (corrigido); o `quick_check` só usa as amostras das janelas "antes da carga" e "durante a carga". As execuções `piloto_s2_01`, `piloto_s3_01` e `piloto_s4_01` **falharam** e não têm dados válidos; seus arquivos foram apagados no dia 2.

**Dia 2 (29/09/2026), um piloto funcional por cenário, mesma carga provisória, broker como UID 1000, imagem dos clientes `f77ac9e4…`:**

| Execução | Env./Rec. | Perda | Taxa env./entr. (msg/s) | Latência ms: média / mediana / p95 / máx | CPU broker ocioso / carga (média; máx) | Memória ocioso / carga |
|---|---|---|---|---|---|---|
| piloto_s1_02 | 300/300 | 0% | 10,03 / 10,03 | 1,589 / 1,528 / 1,894 / 3,792 | 0,08% / 0,53% (máx 0,74%) | 2,39 / 2,94 MiB |
| piloto_s2_02 | 300/300 | 0% | 10,03 / 10,03 | 1,509 / 1,501 / 1,677 / 3,542 | 0,08% / 0,49% (máx 0,56%) | 3,65 / 4,16 MiB |
| piloto_s3_02 | 300/300 | 0% | 10,03 / 10,03 | 1,847 / 1,806 / 2,044 / 3,305 | 0,07% / 0,73% (máx 1,20%) | 3,69 / 4,30 MiB |
| piloto_s4_02 | 300/300 | 0% | 10,03 / 10,03 | 1,828 / 1,763 / 2,092 / 4,471 | 0,07% / 0,75% (máx 1,13%) | 3,11 / 3,73 MiB |

Logs conferidos: s2 e s4 com `u'tcc_user'`; s3 e s4 com `negotiated TLSv1.3 cipher TLS_AES_256_GCM_SHA384` no broker e nos dois clientes; nenhum aviso de permissão.

**Leitura cautelosa do dia 2 (n = 1 por cenário; não é evidência estatística):** os cenários com TLS mostraram latência mediana cerca de 0,25–0,30 ms maior e CPU do broker sob carga cerca de 0,2 ponto percentual maior que os sem TLS. A direção é coerente com H1, mas a carga continua leve demais e uma execução por cenário não permite conclusão. Dois cuidados: (a) a latência é fim a fim e inclui a cifragem e decifragem nos clientes, não só no broker; a CPU do broker é a métrica que isola o custo no broker; (b) a mediana do s1 no dia 2 (1,53 ms) ficou acima da faixa do dia 1 (1,30–1,37 ms). Causas possíveis, não verificadas: imagem dos clientes diferente, escalonamento de frequência da CPU, app do Claude aberto durante a execução. Isso reforça fixar o governor, fixar a imagem e fechar aplicativos nas medições (seção 9, item 12; seção 10).

**Interpretação (dia 1):** a instrumentação funciona e as medições são estáveis entre execuções (latência mediana entre 1,30 e 1,37 ms; CPU sob carga entre 0,41% e 0,49%). Porém, 10 msg/s é carga leve demais: o broker usa menos de 1% de um núcleo. Nessa situação, diferenças entre cenários tendem a ficar dentro do ruído, e o experimento pode deixar de rejeitar H0 da hipótese 1 por falta de sensibilidade, e não por ausência de efeito. Os pilotos precisam calibrar uma carga normal mensurável e sem saturação. Os máximos de latência no início sugerem descartar um período de warm-up.

---

## 7. Problemas técnicos (7.1–7.5 resolvidos no dia 2; 7.6 parcial)

**Status no dia 2: 7.1 a 7.5 RESOLVIDOS e validados** (quatro cenários com 300/300). As soluções adotadas diferem em parte das propostas no dia 1: em vez de `chmod 644` na chave ou `chown 1883`, o broker passou a rodar como UID 1000 e chave e `passwd` ficaram com modo 600 e dono `joao` (seção 4.4). O texto original do dia 1 foi mantido abaixo como histórico. **7.6 continua parcialmente aberto.**

As correções abaixo (texto do dia 1) **não haviam sido testadas** naquele dia.

### 7.1 Estado da máquina
Na noite do dia 1, o autor rodou `pkill -f collect_stats`, `docker compose down` e `docker ps`, que voltou vazio. Estado limpo.

### 7.2 Certificados não existem (causa confirmada da falha de s3 e s4)
O `gen_certs.sh` faz `cd certs` antes de criar a pasta e abortou com "Arquivo ou diretório inexistente". Sem `ca.crt`, o `tls_set` dos clientes lança erro imediato (fora do laço de nova tentativa) e os contêineres caem em segundos; por isso apareceu `no containers for project "tcc-mqtt"`. É provável que o Docker tenha criado `./certs` vazia e com dono root ao montar o volume.

```bash
cd ~/tcc-mqtt
ls -ld certs            # se o dono for root:
sudo rm -rf certs       # está vazia
```

Correção no `gen_certs.sh`: trocar a linha `cd "$(dirname "$0")/../certs"` por

```bash
mkdir -p "$(dirname "$0")/../certs"
cd "$(dirname "$0")/../certs"
```

### 7.3 Permissão da chave do servidor (provável próximo erro de s3 e s4)
O Mosquitto no contêiner roda como usuário `mosquitto` (UID 1883, a confirmar na imagem). O `gen_certs.sh` deixa `server.key` com modo 640 e dono joao (UID 1000), ilegível para o UID 1883. No teste do assistente, o Mosquitto 2.0.18 falhou com "Unable to load server key file… Permission denied" justamente com 640, o que mostra que a chave é lida depois da queda de privilégios. **O assistente havia afirmado que isso era problema só do teste local; provavelmente estava errado.** Correção proposta no `gen_certs.sh`: `chmod 644 server.key`, aceitável em laboratório isolado com chave descartável (declarar) — ou `sudo chown 1883:1883 server.key && chmod 600`. A `ca.key` não é usada pelo broker e pode continuar restrita.

### 7.4 Arquivo `passwd` ilegível (provável causa da falha de s2; afeta s4)
Criado pelo contêiner como root, com modo 600: o `git add` falhou com "Permissão negada", e o broker (UID 1883) também não deve conseguir lê-lo. A instrução dada no fim do dia (`sudo chown $USER:$USER`) resolve o Git, mas **não** o broker. Correção proposta:

```bash
sudo chown 1883:1883 broker/config/passwd
sudo chmod 600 broker/config/passwd
grep -qx 'broker/config/passwd' .gitignore || echo 'broker/config/passwd' >> .gitignore
```

O Mosquitto 2.0.18 avisou que versões futuras recusariam `passwd` sem dono `mosquitto` ou com leitura pública; a 2.1.2 pode já recusar, e dono 1883 com modo 600 atende. Para recriar o arquivo, usar o método com contêiner:

```bash
docker run --rm -v "$PWD/broker/config:/cfg" eclipse-mosquitto@sha256:38c0da4f2ef84284d47b3b3eeea1cb3bdeabe81ee10caf0cd5c5ff61ee3ea408 mosquitto_passwd -c -b /cfg/passwd tcc_user senha_tcc_2026
```

Evitar `sudo apt install mosquitto`: instala e inicia um broker de sistema em segundo plano, que consumiria recursos durante as medições.

### 7.5 Script de execução aborta sem limpar (bug)
Com `set -e`, o `docker compose wait subscriber` devolve o código de saída do assinante. Se ele falha, o script aborta sem derrubar os contêineres e sem parar o coletor, porque o `trap` só cobre INT e TERM, não EXIT. Foi o que embaralhou os logs quando os quatro cenários foram colados de uma vez. Além disso, se o assinante já saiu antes do `wait`, o compose responde "no containers" (hipótese: o `compose wait` só acompanha contêineres em execução). Correção proposta para `run_scenario.sh` e `run_once.sh`:

```bash
docker compose down --remove-orphans > /dev/null 2>&1 || true   # limpeza no início
trap cleanup EXIT                                                  # além de INT/TERM
SUB_RC=$(docker wait subscriber 2>/dev/null || echo 99)            # funciona com contêiner já encerrado
if [ "$SUB_RC" != "0" ]; then
  docker compose logs broker subscriber publisher
  echo "FALHA: assinante saiu com código $SUB_RC" >&2
  exit 1                                                           # o trap EXIT faz a limpeza
fi
```

Até corrigir: **rodar um cenário por vez**, nunca vários comandos colados de uma vez.

### 7.6 Pendências menores
~~Imprimir a versão TLS negociada~~ (feito no dia 2: TLSv1.3). Ainda abertos: **confirmar o commit** do fim do dia 2; **fixar `python:3.12-slim` por digest** no `clients/Dockerfile` (`docker image inspect python:3.12-slim` não encontra a imagem base com o image store do containerd; usar `docker buildx imagetools inspect python:3.12-slim | awk '/^Digest:/{print $2; exit}'` e conferir se começa com `sha256:f77ac9e4…`); **acrescentar `lscpu` e `lscpu -e` ao `ambiente.txt`** (o arquivo não tinha o modelo da CPU, ao contrário do que dizia a versão do dia 1 deste documento); criar rotina de **backup de `data/`** fora do Git.

---

## 8. Próximos passos, em ordem (revisado no dia 2)

1. ~~Corrigir 7.2–7.5~~ (feito) e **confirmar o commit** (`git log -1`); fixar o digest da imagem dos clientes; completar o `ambiente.txt` com `lscpu`.
2. ~~Rodar s1–s4 e confirmar 300/300~~ (feito no dia 2).
3. ~~Registrar a versão TLS negociada~~ (TLSv1.3). Falta **decidir** a configuração de TLS (seção 9, item 1).
4. **Plano de análise antes de coletar** (seção 9, item 9): para cada hipótese, métrica, janela, comparação, teste, α e correção para múltiplas comparações. É o próximo passo recomendado, porque orienta o desenho do flood e dos pilotos.
5. Levar ao orientador as decisões marcadas na seção 9 (TLS, `cpuset`, três condições de carga, governor da CPU, estratégia de credenciais do atacante).
6. Projetar e implementar o gerador de flood (seção 9, itens 2, 10 e 11), com fases antes/durante/depois do ataque e série temporal para o tempo de recuperação.
7. Ajustar o publicador para registrar PUBACK (`on_publish`) e medir a taxa de envio corretamente (seção 4.2).
8. Pilotos de calibração: varredura de carga normal no s1 até CPU mensurável sem saturação, com critério de escolha fixado antes; calibrar a intensidade do flood sem saturar a máquina; definir warm-up, durações e critério do tempo de recuperação; confirmar 30 repetições pela variabilidade.
9. Script de lote com ordem randomizada e registro de metadados de cada execução (digest das imagens, governor, frequência, carga do host).
10. Pipeline de análise: limpeza, descarte do warm-up, estatísticas por execução, Shapiro-Wilk, t ou Mann-Whitney, tamanho de efeito e gráficos em matplotlib.
11. Em paralelo, começar a monografia pelos capítulos que não dependem de dados (Introdução, Fundamentação, Trabalhos Relacionados), convertendo o texto da proposta para o passado e aplicando as correções da seção 11.

---

## 9. Decisões pendentes (validar com o orientador quando indicado)

1. **Versão do TLS.** As configurações s3 e s4 têm `tls_version tlsv1.2`, colocado pelo assistente **sem discussão prévia**. **Confirmado no dia 2:** a opção define a versão **mínima**, e o handshake negocia TLS 1.3 (`TLS_AES_256_GCM_SHA384`). Decidir se a versão será fixada explicitamente (1.3 como padrão atual, ou 1.2) e justificar. A escolha afeta a hipótese 3: o handshake do TLS 1.3 tem uma ida e volta a menos.
2. **Desenho do flood.** Tipos: flood de CONNECT (hipótese 3, com handshake completo a cada conexão e sem retomada de sessão TLS) e flood de PUBLISH. Atacante sem credenciais, conforme a hipótese 2. Consequência a registrar: em s2 e s4, o atacante não autenticado nem consegue publicar, e o flood de PUBLISH vira tentativa de conexão recusada; esse é justamente o mecanismo da hipótese 2. Tópico do ataque: tópico sem assinantes, para o assinante legítimo não virar gargalo, ou o mesmo tópico da carga legítima. Parâmetros: conexões ou mensagens por segundo, número de processos atacantes, duração das fases e QoS e payload do atacante.
3. **Interação entre as hipóteses 2 e 3.** Em s4, as credenciais só são verificadas depois do handshake TLS completo, então um atacante sem senha ainda impõe todo o custo criptográfico. O efeito protetor da autenticação pode ser menor com TLS ligado. Se os dados mostrarem isso, é um achado a discutir, não um defeito.
4. **Isolamento de CPU (`cpuset`).** Opção para reduzir a disputa entre atacante e broker. **Topologia confirmada no dia 2:** CPUs lógicas 0 e 2 formam o núcleo físico 0; 1 e 3, o núcleo físico 1. Como o broker do Mosquitto roda em uma única thread (teto prático de ~100% de `cpu_pct`), a proposta é: broker em `cpuset: "0"`, sem nada fixado na CPU 2 (irmã), e clientes e atacante em `cpuset: "1,3"`. Processos do host (dockerd, coletor, sistema) continuam livres para usar qualquer CPU; isolamento total exigiria `isolcpus`, provavelmente desnecessário. Decidir com o orientador.
5. **Uso do `psutil`.** Sugestão: medir a CPU total do host durante as execuções, para detectar saturação da máquina, que é uma ameaça à validade. Isso também dá ao `psutil`, citado na proposta, um papel concreto.
6. **Critério operacional do tempo de recuperação.** Por exemplo: primeiro instante após o fim do ataque em que a latência mediana e a taxa de entrega, em janelas de 1 s, ficam dentro de X% da linha de base por N segundos consecutivos. X e N a definir nos pilotos.
7. **Carga normal final:** número de clientes, taxa, QoS e payload, justificados com Patel e Gamess (2024).
8. **Randomização** da ordem das execuções, por exemplo em blocos, com as quatro configurações sorteadas a cada bloco.

---

**Itens acrescentados no dia 2 (análise da proposta):**

9. **Operacionalização das hipóteses (plano de análise).** Fixar antes da coleta, para cada hipótese: métrica(s), janela, comparação, teste, α e correção para múltiplas comparações (ex.: Holm), porque H1 envolve duas métricas e duas condições, e H2/H3 mais de uma comparação. H2 e H3 são efeitos de interação (cenário × condição). Sugestão do assistente: definir o "impacto" como degradação **dentro da mesma execução** (métrica na fase de ataque em relação à linha de base pré-ataque) e comparar H2: s2 vs s1 e s4 vs s3; H3: s3 vs s1 e s4 vs s2, sob flood de CONNECT. Sem isso, a banca pode argumentar que os testes foram escolhidos depois de ver os dados.
10. **Três condições de carga, não duas.** A H3 exige isolar o flood de CONNECT; logo, "flood de conexões e de publicações" vira, na prática, carga normal + flood de CONNECT + flood de PUBLISH: 4 × 3 × 30 = 360 execuções, ~18 h de máquina se cada execução com ataque levar ~3 min. Viável só com lotes noturnos. É interpretação do escopo aprovado, não ampliação, mas **precisa da validação do autor/orientador**.
11. **Estratégia de credenciais do atacante (H2).** Sem usuário, a rejeição tende a ser barata; com usuário válido e senha errada, o broker provavelmente calcula o hash da senha antes de recusar (não confirmado no código da 2.1; medir no piloto). Em s4 a rejeição só vem depois do handshake TLS completo (item 3). Definir e declarar.
12. **Escalonamento de frequência da CPU.** No dia 2, `lscpu` mostrou ~800 MHz em repouso (mín. 400, máx. 2300 MHz; sem turbo). CPU% e latência dependem da frequência que o governor escolher. Proposta: nas medições, notebook **na tomada**, governor `performance` (conferir com `cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor`; ajustar com `echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor`) e registrar a frequência nos metadados de cada execução. Declarar em Materiais e Métodos.
13. **Critério de escolha da carga normal fixado antes dos pilotos.** Com 1 publicador e 1 assinante conectados uma única vez, a carga normal mede só a cifragem simétrica (com AES-NI, custo pequeno); o handshake não aparece. É plausível não rejeitar H0 de H1 em carga normal, o que é resultado válido. O risco a evitar é "calibrar até aparecer diferença".
14. **QoS e perda.** Com QoS 1, a perda só aparece se o broker descartar mensagens (fila por cliente) ou houver desconexão; sob ataque, o efeito tende a aparecer como latência. Escolher o QoS consciente disso (Patel e Gamess, 2024, variaram o QoS).

---

## 10. Ameaças à validade já identificadas

A principal é a **contenção de recursos**: broker, clientes e atacante dividem 2 núcleos físicos, então parte da degradação sob flood pode vir da máquina e não do broker. O desenho comparativo mitiga (mesmas condições nos quatro cenários), mas a ameaça deve ser declarada, o flood calibrado para não saturar o host e, se possível, a CPU do host monitorada (item 5 da seção 9). Relacionado a isso, sob flood o próprio assinante pode ficar sem CPU, e sua latência passa a incluir atraso do lado do cliente.

Outras: o custo da rede virtual do Docker (igual para todos os cenários); outliers de início, que exigem descarte de warm-up; efeitos de ordem, cache e aquecimento entre execuções, tratados pela randomização; processos em segundo plano no host (fechar navegador e aplicativos durante as execuções); e a carga normal leve demais, com risco de efeito piso para a hipótese 1.

---

**Acrescentadas no dia 2:** (a) **escalonamento de frequência da CPU** (seção 9, item 12); (b) **o app do Claude roda na mesma máquina do experimento** — fechá-lo, junto com navegador e demais aplicativos, durante os lotes de medição; (c) **deriva da imagem por tag** — `python:3.12-slim` mudou de digest entre os dias 1 e 2, então execuções de dias diferentes podem usar software diferente se a imagem não for fixada; (d) **latência fim a fim inclui a criptografia nos clientes**, não só no broker; sob flood, o próprio assinante pode ficar sem CPU (já citado acima), o que reforça o `cpuset`; (e) **o broker usa uma única thread**, então a saturação aparece como `cpu_pct` perto de 100% (e não 400%) — interpretar os gráficos de CPU com essa referência.

## 11. Anotações para a monografia (Materiais e Métodos)

Especificar hardware e versões da seção 3, incluindo o digest da imagem do broker. Declarar que a latência é medida por timestamp no payload com relógio único do host. Incluir a frase sobre o cAdvisor: "optou-se por não executar o cAdvisor durante as medições, por ler a mesma fonte de dados da API do Docker e introduzir carga adicional de processamento na máquina hospedeira". Informar a convenção de CPU (100% = um núcleo lógico, máximo de 400%) junto dos gráficos. Declarar RSA 2048 e registrar nas limitações que ECDSA reduziria o custo do handshake. Declarar MQTT 3.1.1, QoS e demais parâmetros com justificativa. Mencionar que as configurações usam `persistence false`, que o sistema roda em SSD dedicado e que os scripts, as configurações e os dados estão no repositório. Registrar o tratamento de permissões da chave e do `passwd` (seções 7.3 e 7.4), se a solução de leitura pública da chave for adotada. As limitações da proposta passam para a Conclusão, revisadas conforme o que ocorrer.

---

**Acrescentadas no dia 2:** declarar que o broker roda com UID/GID 1000 (sem queda de privilégios) e que chave e `passwd` têm modo 600; que o TLS negociado foi 1.3 com `TLS_AES_256_GCM_SHA384` (e a configuração de versão mínima adotada); que no Mosquitto 2.1 `password_file` está obsoleto em favor do plugin password-file; o modelo exato da CPU (i3-7020U, 2C/4T, sem turbo, AES-NI) e a política de frequência adotada; os digests das duas imagens.

**Correções do texto da proposta a aplicar na monografia (levantadas no dia 2):** (1) na seção 4.3, "variáveis dependentes, representadas pelas métricas descritas na Seção 4.1" aponta para a seção errada — as métricas estão na 3.1.4 e na 4.4; (2) as citações misturam "Patel **and** Gamess", "Vaccari, Aiello **and** Cambiaso" e "(WAZLAWICK, 2020)" em caixa alta — padronizar ("Patel e Gamess (2024)", "Wazlawick (2020)") ajustando o estilo bibliográfico do template para português, não à mão; (3) na Tabela 1, conferir no artigo o que justifica "Parcial" em TLS/Aut. para Patel e Gamess (2024), pois a banca pode perguntar; (4) o Resumo aparece como capítulo 1 na proposta, mas na monografia é elemento pré-textual, sem numeração; (5) as instruções do projeto falam em "sete referências" mas listam oito.

## 12. Cronograma, esforço e risco de prazo

Estimativa feita na conversa, antes do início: 200 a 320 horas no total (aprendizado 40–60 h; implementação 50–70 h; execução 20–30 h; análise 25–35 h; escrita 50–70 h; preparação da defesa 15–25 h), com dedicação de 10 a 20 h por semana e defesa em dezembro. O autor começava praticamente do zero em Docker, Python/Paho, Linux e pandas.

**Risco:** a estimativa supunha início em agosto; a execução começou em 23/09. Até meados de dezembro restam cerca de 11 a 12 semanas. A 15 h por semana, isso dá cerca de 170–180 h, abaixo do limite inferior da estimativa. O ambiente básico ficou pronto em um dia, o que reduz o bloco de aprendizado e implementação, mas o prazo segue apertado. Mitigações: chegar perto de 20 h por semana; automatizar as execuções em lote para rodar à noite; escrever a monografia em paralelo desde já; não ampliar o escopo. **Confirmar as datas exatas de entrega do texto e da defesa.**

---

## 13. Armadilhas e erros já cometidos (para não repetir)

- O pacote `mosquitto-clients` **não** inclui o `mosquitto_passwd`, ao contrário do que o assistente disse; ele vem no pacote `mosquitto`.
- A tag `eclipse-mosquitto:2.1.2` **não existe** no Docker Hub; a imagem foi fixada por digest.
- Processos iniciados em segundo plano (`&`) por script bash herdam o SIGINT ignorado. O coletor não parava com `kill -INT`, o que travou o `run_once.sh`; corrigido com SIGTERM e tratamento dos dois sinais no Python.
- `gen_certs.sh` entra na pasta antes de criá-la (seção 7.2).
- A afirmação de que a permissão da `server.key` só afetava o teste local provavelmente estava errada (seção 7.3).
- `tls_version tlsv1.2` foi incluído sem discussão (seção 9, item 1).
- `set -e` com `docker compose wait` aborta sem limpeza (seção 7.5).
- Arquivos criados de dentro de contêineres ficam com dono root: afeta Git e leitura pelo broker.
- Nunca colar vários `run_scenario.sh` de uma vez enquanto o script não tiver limpeza garantida.
- Ao usar `sed` ou comandos com textos de exemplo, substituir os marcadores: o e-mail do Git chegou a ser configurado com `SEU_ID` literal.
- **Arquivos gravados pelo assistente na pasta conectada chegam com modo 600.** Como o `COPY` do Dockerfile preserva o modo, os `.py` ficaram ilegíveis para o UID 1000 dentro da imagem (`Permission denied` no dia 2). Corrigido com `COPY --chmod=644`; depois de o assistente gravar arquivos, rodar `chmod 644` nos arquivos lidos por contêineres e `chmod 755 scripts/*.sh`.
- Com o image store do containerd, `docker image inspect python:3.12-slim` não encontra a imagem base usada pelo BuildKit; usar `docker buildx imagetools inspect`.
- Colar comandos no terminal às vezes insere `^[[200~` (bracketed paste) antes do primeiro comando, que então falha com "comando não encontrado". Conferir a primeira linha e repetir se necessário.
- O documento do dia 1 dizia que o modelo da CPU estava no `ambiente.txt`; não estava.

---

## 14. Registro do dia 2 (29/09/2026, ~1 h de sessão)

**Análise da proposta final (PDF) e deste documento.** Levantadas as fragilidades metodológicas registradas na seção 9 (itens 9 a 14) e na seção 10, e as correções de texto da seção 11.

**Implementação.** O assistente passou a ler e gravar diretamente em `~/tcc-mqtt`. Arquivos alterados: `docker-compose.yml` (broker com `user: "1000:1000"`), `scripts/gen_certs.sh`, `scripts/run_scenario.sh`, `scripts/run_once.sh`, `clients/publisher.py`, `clients/subscriber.py` e `clients/Dockerfile`. Antes de entregar, o fluxo s4 (TLS + senha, broker sem root, arquivos 600) foi testado no ambiente do assistente com Mosquitto 2.0.18 fora do Docker: conexão aceita com TLSv1.3; senha errada levou o assinante a sair com código 2.

**Comandos executados pelo autor:** `chmod +x scripts/*.sh`; remoção dos CSVs de `piloto_s{2,3,4}_01`; `sudo chown -R joao:joao certs` (a pasta tinha sido criada pelo Docker como root); `./scripts/gen_certs.sh`; `sudo chown joao:joao broker/config/passwd && chmod 600`; primeira tentativa de s1 e s2 falhou por `Permission denied` nos `.py` (seção 13); após `chmod 644` e `COPY --chmod=644`, **s1, s2, s3 e s4 rodaram com 300/300** (seção 6).

**Fim da sessão:** comandos de commit, fixação do digest e complemento do `ambiente.txt` passados ao autor; **confirmar na próxima sessão se foram executados.**
