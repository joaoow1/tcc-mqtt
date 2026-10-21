# Avaliação experimental do impacto de TLS e autenticação no desempenho de um broker MQTT sob carga e ataques de flood

Trabalho de conclusão de curso que avalia experimentalmente o custo da autenticação
por usuário/senha e do TLS 1.3 no desempenho e na resiliência de um broker MQTT
(Eclipse Mosquitto), sob carga normal e sob ataques de inundação. Quatro cenários de
segurança são submetidos a três condições de carga em 360 execuções aleatorizadas em
blocos, com coleta automatizada de latência, CPU, memória e métricas de resiliência e
análise estatística fixada antes da coleta.

- **Autor:** João Otávio Quevedo e Silva
- **Orientador:** Prof. Marco Antonio Sandini Trentin
- **Curso:** Bacharelado em Ciência da Computação — Instituto de Tecnologia, Universidade de Passo Fundo (UPF)
- **Monografia:** [`monografia/Monografia.pdf`](monografia/Monografia.pdf)

Os resultados numéricos e sua discussão estão na monografia; este repositório contém o
ambiente experimental, o pipeline de análise e os dados processados que os sustentam.

## Desenho experimental

**Cenários de segurança** (arranjo fatorial 2×2 de autenticação × TLS):

| Cenário | Descrição          | Autenticação | TLS      | Porta |
|---------|--------------------|--------------|----------|-------|
| s1      | Sem segurança      | Não          | Não      | 1883  |
| s2      | Somente autenticação | Sim        | Não      | 1883  |
| s3      | Somente TLS        | Não          | TLS 1.3  | 8883  |
| s4      | Autenticação e TLS | Sim          | TLS 1.3  | 8883  |

**Condições de carga:**

- **C0** — carga normal, sem ataque;
- **C1** — flood de CONNECT (conexões abertas e mantidas ociosas);
- **C2** — flood de PUBLISH (conexão, publicação e encerramento).

O cruzamento dos 4 cenários com as 3 condições dá **12 células**. Cada célula é repetida
30 vezes, em **30 blocos** que contêm as 12 células em **ordem sorteada** por uma semente
fixa (`SEED = 20261018`, em `scripts/plano_principal.py`), totalizando **360 execuções**.
Foram analisadas 359: uma execução da célula s4/C2 não foi realizada (controle de
retomada do lote), conforme relatado na monografia.

**Fases de cada execução** (iguais em todas as condições, inclusive C0):

| Fase | Duração (s) | Conteúdo                                   |
|------|-------------|--------------------------------------------|
| F0   | 10          | ocioso: só o broker                        |
| F1   | 10          | aquecimento (descartado na análise)        |
| F2   | 30          | linha de base (só carga legítima)          |
| F3   | 60          | ataque (em C0, só carga legítima)          |
| F4   | 45          | pós-ataque (recuperação)                   |
| dreno| 5           | encerramento                               |

Carga legítima fixada em **800 msg/s** (QoS 1, ~128 B, um publicador e um assinante) e
intensidade de ataque em **200 tentativas/s**, valores definidos nos testes-piloto. As
métricas primárias são a latência mediana (L50) e a CPU do broker; as definições
operacionais e as hipóteses (H1–H3) estão na monografia (cap. Materiais e métodos) e no
plano de análise (`docs/plano_analise_v1.1.md`).

## Requisitos

- Linux, Docker Engine e Docker Compose (as imagens são fixadas por *digest*);
- Python 3 com os pacotes de `requirements.txt` (análise e figuras);
- OpenSSL (geração dos certificados); o `mosquitto_passwd` é executado a partir da própria
  imagem do broker (ver passo 3).

As versões exatas usadas na coleta principal estão em `ambiente.txt` e no Apêndice A da
monografia.

## Reprodução

A ordem abaixo segue o pipeline implementado nos próprios scripts. Os comandos pressupõem
a raiz do repositório como diretório de trabalho.

### 1. Ambiente de análise

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Os scripts de execução e de análise esperam o interpretador em `.venv/`.

### 2. Certificados (cenários com TLS, s3 e s4)

```bash
./scripts/gen_certs.sh
```

Cria uma CA própria e o certificado do servidor (CN/SAN `broker`, RSA 2048) em `certs/`.
As chaves privadas (`ca.key`, `server.key`) ficam com modo 600 e **não** são versionadas;
apenas `ca.crt` e `server.crt` entram no repositório.

### 3. Arquivo de senhas (cenários com autenticação, s2 e s4)

Os cenários com autenticação exigem `broker/config/passwd` legível, gerado com
`mosquitto_passwd` para o usuário `tcc_user` com a senha `senha_tcc_2026` (as credenciais
de teste definidas em `docker-compose.yml`). O arquivo não é versionado.

O arquivo foi gerado com o `mosquitto_passwd` do próprio contêiner do broker. Comando
utilizado:

```bash
docker run --rm -v "$PWD/broker/config:/cfg" \
  eclipse-mosquitto@sha256:38c0da4f2ef84284d47b3b3eeea1cb3bdeabe81ee10caf0cd5c5ff61ee3ea408 \
  mosquitto_passwd -c -b /cfg/passwd tcc_user senha_tcc_2026
sudo chown "$(id -u):$(id -g)" broker/config/passwd
chmod 600 broker/config/passwd
```

O broker roda no contêiner com o UID/GID do host (`user: "1000:1000"` no
`docker-compose.yml`) e lê o `passwd` com modo 600 e dono do usuário do host.

### 4. Geração do plano

```bash
python scripts/plano_principal.py                 # 360 execuções -> data/raw/principal_plano.txt
python scripts/plano_principal.py --tag ensaio --blocks 1   # ensaio geral (12 execuções)
```

### 5. Coleta (lote)

Com o notebook na tomada e ocioso (`scripts/lote.sh` recusa começar com energia não fixa,
*governor* diferente de `performance`, fora da tomada ou com alterações não commitadas):

```bash
# terminal 1 — fixa a energia da CPU e fica aberto até o fim do lote
sudo ./scripts/energia_fixa.sh

# terminal 2 — executa o lote
systemd-inhibit --what=sleep:idle --who=tcc-mqtt --why="lote" \
    ./scripts/lote.sh data/raw/principal_plano.txt
```

`lote.sh` chama `scripts/run_scenario.sh` para cada execução (com `STRICT=1`), sobe os
contêineres por cenário/condição, coleta os dados e grava os arquivos em `data/raw/`.
Execuções já concluídas são puladas na retomada; execuções com falha vão para
`data/raw/falhas/` e são refeitas.

### 6. Consolidação e testes

```bash
python analysis/summarize_runs.py principal   # data/processed/principal_runs.csv
python analysis/tests.py principal            # data/processed/principal_testes.csv
python analysis/robustez.py                   # data/processed/principal_robustez.csv
```

### 7. Figuras

```bash
python scripts/figuras_principal.py     # fig1, fig2, fig3 (a partir de principal_runs.csv)
python scripts/series_tempo.py          # fig4, fig5 (reprocessa os dados brutos)
python scripts/fig_apendice_energia.py  # figA (Apêndice C)
```

`series_tempo.py` depende dos dados brutos, que **não** estão versionados (ver
[Dados](#dados)); `figuras_principal.py` e `fig_apendice_energia.py` reproduzem a partir dos
dados processados versionados. As figuras já compiladas estão em `monografia/`.

## Estrutura de pastas

```
broker/config/        configuração do Mosquitto por cenário (s1–s4)
certs/                certificados públicos da CA e do servidor (ca.crt, server.crt)
clients/              publicador e assinante legítimos (Paho) e seu Dockerfile
attacker/             gerador de flood (CONNECT/PUBLISH) e seu Dockerfile
monitor/              instrumentação: CPU/memória do broker, ocupação do host e dos
                      contêineres, metadados por execução e validação da medida de CPU
docker-compose.yml    orquestração do ambiente (seleção de cenário por variáveis)
scripts/              geração de plano, execução, certificados e figuras
analysis/             consolidação, testes de hipótese e conferência
docs/                 plano de análise (congelado pela tag plano-analise-v1)
data/processed/       dados processados versionados (ver Dados)
monografia/           fontes LaTeX, figuras e PDF
ambiente.txt          versões e hardware da máquina hospedeira
```

### Scripts de FINAL (coleta principal / análise confirmatória)

- `scripts/plano_principal.py` — gera o plano das 360 execuções;
- `scripts/run_scenario.sh`, `scripts/lote.sh` — executam uma rodada e um lote;
- `scripts/energia_fixa.sh`, `scripts/gen_certs.sh` — fixação de energia e certificados;
- `monitor/collect_stats.py`, `monitor/collect_host.py`, `monitor/run_meta.py`,
  `monitor/valida_cpu_host.py` — coleta e metadados;
- `analysis/summarize_runs.py`, `analysis/tests.py`, `analysis/robustez.py` — consolidação,
  testes de hipótese e análise de robustez;
- `scripts/figuras_principal.py`, `scripts/series_tempo.py`,
  `scripts/fig_apendice_energia.py` — figuras da monografia;
- `analysis/quick_check.py` — conferência rápida de uma execução.

### Scripts de PILOTO / calibração (não entram na análise confirmatória)

- `scripts/plano_cal_atk1.py`, `scripts/plano_cal_atk2.py` — planos dos lotes de
  calibração do ataque;
- `scripts/calibra_carga_s1.sh` — lote de calibração da carga normal;
- `analysis/calibracao_resumo.py`, `analysis/resumo_ataque.py` — resumos dos pilotos.

`scripts/run_once.sh` é legado (equivale a uma execução de s1) e é mantido apenas por
compatibilidade.

## Arquivos de saída

**Por execução** (em `data/raw/`, prefixados pelo `RUN_ID`):

| Arquivo              | Conteúdo                                                        |
|----------------------|-----------------------------------------------------------------|
| `<RUN_ID>_pub.csv`   | envios e confirmações (PUBACK) do publicador                   |
| `<RUN_ID>_sub.csv`   | recebimentos e latência ponta a ponta do assinante             |
| `<RUN_ID>_res.csv`   | CPU e memória do broker (API do Docker, ~1 Hz)                 |
| `<RUN_ID>_host.csv`  | ocupação da CPU do host e de cada contêiner, frequência e temperatura (1 Hz) |
| `<RUN_ID>_atk.csv`   | tentativas do atacante e latência de handshake (condições C1/C2) |
| `<RUN_ID>_phases.csv`| instante de início de cada fase (ns)                           |
| `<RUN_ID>_meta.json` | parâmetros, ambiente, versões, contêineres, *commit* e situação |

**Tabela-mestra** (`data/processed/principal_runs.csv`): uma linha por execução, produzida
por `analysis/summarize_runs.py` a partir dos arquivos brutos. Reúne os identificadores
(`run_id`, `bloco`, `cenario`, `condicao`), o *commit* do plano registrado no `_meta.json`,
as métricas primárias e secundárias por fase (latência L50/L95, CPU, memória, taxas de
envio e entrega, perda, tempo de recuperação), as duas taxas do atacante (lançada e
completada) e os indicadores de validade (ocupação do host, verificação de manipulação).
É a entrada dos testes de hipótese (`analysis/tests.py`) e das figuras de resultados.

## Plano de análise

O plano de análise foi fixado antes da coleta principal: `docs/plano_analise_v1.1.md`,
congelado no commit `7982cc8` e etiquetado como `plano-analise-v1`.

O commit `7982cc8` foi criado em 16/10/2026, antes da coleta, mas só foi enviado ao GitHub
em 20/10/2026, depois dela. A anterioridade do plano em relação à coleta é evidenciada pelo
*hash* desse commit, registrado no `_meta.json` de cada execução (e refletido na coluna
`commit` de `data/processed/principal_runs.csv`).

A seção 1.1 do plano previa um carimbo de data verificável; como o envio ao GitHub ocorreu
após a coleta, essa previsão não se cumpriu, e a anterioridade se apoia apenas nos metadados
das execuções.

## Dados

São versionados apenas os **dados processados** que sustentam diretamente as análises:

- `data/processed/principal_runs.csv` — tabela-mestra das 359 execuções analisadas;
- `data/processed/principal_testes.csv` — testes confirmatórios (H1–H3);
- `data/processed/principal_robustez.csv` — análise de robustez (Apêndice D);
- `data/processed/valida_cpu_host.csv` — validação da medida de ocupação do host (Apêndice B);
- `data/processed/cal1_por_taxa.csv`, `data/processed/diag_pm_por_taxa.csv` — curvas de
  calibração com gerenciamento de energia padrão e com energia fixa; entrada da figura do
  Apêndice C.

Os **dados brutos** (`data/raw/`), com os CSVs por execução, não são versionados por terem
vários *gigabytes*; `data/` está no `.gitignore` e os arquivos processados foram adicionados
explicitamente. Apenas as figuras de série temporal (fig4/fig5) exigem os brutos para serem
reproduzidas; as demais, inclusive a do Apêndice C (figA), reproduzem a partir dos dados
processados versionados. As figuras já compiladas estão em `monografia/`.

## Licença

O código deste repositório é licenciado sob a [Licença MIT](LICENSE).

A licença **não** cobre a classe LaTeX `monografia/upf-ccc.cls` nem os logotipos da UPF em
`monografia/fig/`, que pertencem a seus respectivos detentores e são incluídos apenas para a
composição da monografia.
