"""Coletor de CPU e memória de um contêiner (roda no host, com o .venv ativo).

Lê o fluxo de estatísticas da API do Docker, a mesma fonte usada pelo
comando `docker stats`, e grava uma linha por amostra (cerca de 1 por segundo).

Uso:
    python monitor/collect_stats.py --container broker --out data/raw/teste_res.csv

Encerra sozinho quando o contêiner para, com Ctrl+C (SIGINT) ou com SIGTERM.

Colunas do CSV:
    t_ns          instante da amostra no relógio do host (mesmo relógio do
                  timestamp das mensagens, o que permite alinhar as séries)
    cpu_pct       uso de CPU no intervalo, na convenção do `docker stats`:
                  100% = um núcleo lógico inteiro; o máximo é n_cpus x 100%
    cpu_total_ns  CPU acumulada consumida pelo contêiner desde que iniciou (ns)
    mem_bytes     memória em uso (uso total menos cache de arquivos inativo,
                  mesmo cálculo do `docker stats` em cgroup v2). Inclui o cache
                  de arquivos ativo: a primeira execução depois de um boot sai
                  ~8 MiB maior, porque o binário e as bibliotecas do broker são
                  lidos do disco e cobrados do cgroup dele (verificado em
                  03/10/2026). Mantida só para comparação com os CSVs antigos.
    mem_anon_bytes   memória anônima (heap, filas, sessões, contexto TLS):
                     a métrica de memória do broker usada na análise
    mem_file_bytes   cache de arquivos cobrado do contêiner
    mem_kernel_stack_bytes, mem_slab_bytes, mem_sock_bytes
                     memória de kernel (pilhas, slab, buffers de socket);
                     descritivas, relevantes sob flood de conexões
    n_cpus        núcleos lógicos visíveis

Campos de memória ausentes na API (ex.: cgroup v1) ficam vazios.
"""
import argparse
import csv
import signal
import sys
import time

import docker


MEM_FIELDS = ["anon", "file", "kernel_stack", "slab", "sock"]
HEADER = (["t_ns", "cpu_pct", "cpu_total_ns", "mem_bytes"]
          + [f"mem_{k}_bytes" for k in MEM_FIELDS] + ["n_cpus"])


def parse_sample(s):
    """Converte uma amostra da API em uma linha do CSV (lista na ordem de HEADER,
    sem o t_ns).

    Retorna None quando ainda não há amostra anterior para calcular o delta
    (acontece na primeira leitura do fluxo).
    """
    cpu = s.get("cpu_stats", {})
    pre = s.get("precpu_stats", {})
    try:
        total = cpu["cpu_usage"]["total_usage"]
        cpu_delta = total - pre["cpu_usage"]["total_usage"]
        sys_delta = cpu["system_cpu_usage"] - pre["system_cpu_usage"]
    except KeyError:
        return None
    if sys_delta <= 0:
        return None

    n_cpus = cpu.get("online_cpus") or len(cpu["cpu_usage"].get("percpu_usage") or [1])
    cpu_pct = cpu_delta / sys_delta * n_cpus * 100.0

    mem = s.get("memory_stats", {})
    usage = mem.get("usage", 0)
    stats = mem.get("stats", {})
    cache = stats.get("inactive_file", stats.get("total_inactive_file", 0))
    mem_bytes = max(0, usage - cache)

    extra = [stats.get(k, "") for k in MEM_FIELDS]
    return [f"{cpu_pct:.3f}", total, mem_bytes] + extra + [n_cpus]


def get_container(client, name, timeout=30):
    """Espera o contêiner existir (o compose pode ainda estar subindo)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            return client.containers.get(name)
        except docker.errors.NotFound:
            time.sleep(0.5)
    return None


def _stop(signum, frame):
    raise KeyboardInterrupt


def main():
    # Processos iniciados em segundo plano por scripts bash herdam o SIGINT
    # como ignorado; os dois handlers garantem que o coletor sempre encerre.
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    ap = argparse.ArgumentParser()
    ap.add_argument("--container", default="broker")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    # version="auto" negocia a versão da API com o daemon instalado
    client = docker.from_env(version="auto")
    container = get_container(client, args.container)
    if container is None:
        print(f"[stats] contêiner '{args.container}' não encontrado", flush=True)
        sys.exit(1)

    n = 0
    with open(args.out, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        print(f"[stats] coletando '{args.container}' -> {args.out}", flush=True)
        try:
            for sample in container.stats(stream=True, decode=True):
                t_ns = time.time_ns()
                parsed = parse_sample(sample)
                if parsed is None:
                    continue
                writer.writerow([t_ns] + parsed)
                f.flush()  # grava a cada amostra: nada se perde se o processo for interrompido
                n += 1
        except KeyboardInterrupt:
            pass
        except (docker.errors.APIError, docker.errors.NotFound):
            pass  # contêiner removido durante a coleta
    print(f"[stats] {n} amostras gravadas", flush=True)


if __name__ == "__main__":
    main()
