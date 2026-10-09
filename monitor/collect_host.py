#!/usr/bin/env python3
"""Coleta, a cerca de 1 Hz, a ocupação da CPU do host, o uso de repouso
profundo, a CPU de cada contêiner do experimento, a frequência e a temperatura.

Roda no host, com o .venv do projeto, em paralelo ao collect_stats.py.
Encerra com SIGINT ou SIGTERM. O CSV é gravado a cada amostra.

Por que não o psutil.cpu_percent (versão até 07/10/2026)
--------------------------------------------------------
O psutil calcula a CPU como (user+system+...)/(soma de todos os campos do
/proc/stat). Os campos de tempo ocupado (user, system, softirq...) são
amostrados no tique do kernel; os de ocioso (idle, iowait) são contabilizados
com precisão pelo modo sem tique (NO_HZ). Quando a atividade dos processos tem
um ritmo próximo do tique, a amostragem erra muito (no cal2, a 2000 msg/s, a
CPU do host variou de 1,6% a 41% entre execuções iguais).

A medida usada agora, busy, depende só da parte precisa:
    busyN = 1 - delta(idle + iowait da CPU N) / delta(tempo de parede)
O /proc/stat exporta esses campos em unidades de 1/USER_HZ (10 ms), o que dá
resolução de ~1 ponto percentual por CPU numa amostra de 1 s; por fase, a
média é exata. As colunas antigas (cálculo do psutil) continuam no CSV, com o
prefixo legacy_, para comparação.

Repouso profundo (prova de energia fixa por amostra)
----------------------------------------------------
Lê os contadores do cpuidle (/sys/devices/system/cpu/cpuN/cpuidle/stateK/
usage e time) dos estados com latência de despertar maior que --lat-us
(padrão 10 us, o mesmo do energia_fixa.sh). Com o bloqueio ativo, deep_n e
deep_us ficam em zero a execução inteira.
Obs.: o cpuidle credita o tempo de um estado na SAÍDA dele, por isso os
contadores servem para detectar uso, não para medir ocupação por segundo.

CPU dos contêineres
-------------------
Para cada nome em --containers, lê o usage_usec do cpu.stat do cgroup do
contêiner (contabilidade exata do escalonador, a mesma fonte do docker stats),
sem abrir um fluxo de estatísticas no daemon do Docker. Contêiner ainda não
iniciado ou já encerrado: colunas vazias.

Colunas:
  t_ns              relógio do host (time.time_ns), o mesmo das mensagens
  busy_pct          ocupação média das CPUs lógicas, 0-100 (medida exata)
  busyN_pct         ocupação da CPU lógica N, 0-100
  user_pct, system_pct, softirq_pct, iowait_pct
                    divisão do tempo da máquina, 0-100 em relação ao tempo de
                    parede (numeradores amostrados no tique: só descritivos)
  deep_n, deep_us   usos e tempo (us) em estados de repouso profundo no
                    intervalo, somados em todas as CPUs
  cg_<nome>_ns      CPU acumulada do contêiner <nome> (ns)
  cg_<nome>_pct     CPU do contêiner no intervalo (100% = um núcleo lógico)
  freqN_mhz         frequência informada da CPU lógica N (pouco confiável com
                    energia fixa; só descritiva)
  temp_pkg_c        temperatura do pacote (coretemp), se disponível
  legacy_cpu_pct, legacy_cpuN_pct
                    cálculo antigo do psutil (para comparação)

Uso:
  python monitor/collect_host.py --out data/raw/<RUN_ID>_host.csv \\
      --containers broker,subscriber,publisher,attacker
  python monitor/collect_host.py --selftest --containers broker
"""
import argparse
import csv
import glob
import os
import signal
import sys
import time

import psutil

try:
    import docker
except ImportError:
    docker = None

PERIOD_S = 1.0
CLK_TCK = os.sysconf("SC_CLK_TCK")
CPU_SYS = "/sys/devices/system/cpu"
stop = False


def _stop(signum, frame):
    global stop
    stop = True


# ------------------------------------------------------------------ /proc/stat

def read_proc_stat(n_cpu):
    """Tempos por CPU lógica, em segundos: dict cpu -> dict de campos."""
    names = ["user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal",
             "guest", "guest_nice"]
    out = {}
    with open("/proc/stat") as f:
        for line in f:
            if not line.startswith("cpu") or line.startswith("cpu "):
                continue
            parts = line.split()
            cpu = int(parts[0][3:])
            vals = [int(x) / CLK_TCK for x in parts[1:1 + len(names)]]
            vals += [0.0] * (len(names) - len(vals))
            out[cpu] = dict(zip(names, vals))
    return out


def legacy_busy_total(t):
    """Fórmula do psutil: total exclui guest/guest_nice (já contidos em user/nice)."""
    total = sum(t[k] for k in ("user", "nice", "system", "idle", "iowait", "irq",
                               "softirq", "steal"))
    busy = total - t["idle"] - t["iowait"]
    return busy, total


# ------------------------------------------------------------------ cpuidle

def deep_state_files(n_cpu, lat_us):
    """Lista (usage_path, time_path) dos estados com despertar > lat_us."""
    files = []
    for cpu in range(n_cpu):
        for st in sorted(glob.glob(f"{CPU_SYS}/cpu{cpu}/cpuidle/state*")):
            try:
                with open(st + "/latency") as f:
                    lat = int(f.read())
            except (OSError, ValueError):
                continue
            if lat > lat_us:
                files.append((st + "/usage", st + "/time"))
    return files


def read_deep(files):
    n = us = 0
    for up, tp in files:
        try:
            with open(up) as f:
                n += int(f.read())
            with open(tp) as f:
                us += int(f.read())
        except (OSError, ValueError):
            pass
    return n, us


# ------------------------------------------------------------------ cgroups

class CgroupReader:
    """Resolve o cpu.stat do cgroup de cada contêiner e lê o usage_usec."""

    def __init__(self, names):
        self.names = names
        self.paths = {n: None for n in names}
        self.next_try = {n: 0.0 for n in names}
        self.client = None
        if names and docker is not None:
            try:
                self.client = docker.from_env(version="auto")
            except Exception as e:
                print(f"[host] sem acesso ao Docker ({e}); CPU dos contêineres vazia", flush=True)

    def _resolve(self, name):
        if self.client is None:
            return None
        try:
            c = self.client.containers.get(name)
        except Exception:
            return None
        state = c.attrs.get("State", {})
        if not state.get("Running"):
            return None
        pid, cid = state.get("Pid"), c.attrs.get("Id", "")
        candidates = []
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                for line in f:
                    if line.startswith("0::"):
                        candidates.append("/sys/fs/cgroup" + line[3:].strip() + "/cpu.stat")
        except OSError:
            pass
        candidates += [f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/cpu.stat",
                       f"/sys/fs/cgroup/docker/{cid}/cpu.stat"]
        for p in candidates:
            if os.path.exists(p):
                return p
        return None

    def read(self):
        """dict nome -> usage em ns (ou None)."""
        out = {}
        now = time.monotonic()
        for n in self.names:
            if self.paths[n] is None and now >= self.next_try[n]:
                self.paths[n] = self._resolve(n)
                self.next_try[n] = now + 2.0
            val = None
            if self.paths[n] is not None:
                try:
                    with open(self.paths[n]) as f:
                        for line in f:
                            if line.startswith("usage_usec"):
                                val = int(line.split()[1]) * 1000
                                break
                except OSError:
                    self.paths[n] = None      # contêiner encerrado (cgroup removido)
            out[n] = val
        return out


# ------------------------------------------------------------------ outros

def read_temp_pkg():
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    entries = temps.get("coretemp", [])
    for e in entries:
        if e.label.startswith("Package"):
            return e.current
    if entries:
        return max(e.current for e in entries)
    return None


def read_freqs(n_cpu):
    try:
        freqs = [fr.current for fr in psutil.cpu_freq(percpu=True)]
    except (AttributeError, OSError, TypeError):
        freqs = []
    return freqs if len(freqs) == n_cpu else [None] * n_cpu


def fmt(x, nd=2):
    return "" if x is None else f"{x:.{nd}f}"


# ------------------------------------------------------------------ amostragem

class Sampler:
    def __init__(self, n_cpu, lat_us, containers):
        self.n_cpu = n_cpu
        self.deep_files = deep_state_files(n_cpu, lat_us)
        self.cg = CgroupReader(containers)
        self.prev = None

    def snapshot(self):
        return {
            "t_ns": time.time_ns(),
            "mono_ns": time.monotonic_ns(),
            "stat": read_proc_stat(self.n_cpu),
            "deep": read_deep(self.deep_files),
            "cg": self.cg.read(),
        }

    def step(self):
        """Nova amostra; devolve o dict de valores do intervalo (ou None na 1ª)."""
        cur = self.snapshot()
        prev, self.prev = self.prev, cur
        if prev is None:
            return None
        dt = (cur["mono_ns"] - prev["mono_ns"]) / 1e9
        if dt <= 0:
            return None
        n = self.n_cpu
        busy, legacy = [], []
        comp = {"user": 0.0, "system": 0.0, "softirq": 0.0, "iowait": 0.0}
        for cpu in range(n):
            a, b = prev["stat"].get(cpu), cur["stat"].get(cpu)
            if a is None or b is None:
                busy.append(None)
                legacy.append(None)
                continue
            idle = (b["idle"] + b["iowait"]) - (a["idle"] + a["iowait"])
            busy.append(min(100.0, max(0.0, 100.0 * (1.0 - idle / dt))))
            lb_a, lt_a = legacy_busy_total(a)
            lb_b, lt_b = legacy_busy_total(b)
            legacy.append(100.0 * (lb_b - lb_a) / (lt_b - lt_a) if lt_b > lt_a else None)
            comp["user"] += (b["user"] + b["nice"]) - (a["user"] + a["nice"])
            comp["system"] += b["system"] - a["system"]
            comp["softirq"] += b["softirq"] - a["softirq"]
            comp["iowait"] += b["iowait"] - a["iowait"]
        valid = [x for x in busy if x is not None]
        lvalid = [x for x in legacy if x is not None]
        cg_pct = {}
        for name, v in cur["cg"].items():
            pv = prev["cg"].get(name)
            cg_pct[name] = 100.0 * (v - pv) / (dt * 1e9) if (v is not None and pv is not None and v >= pv) else None
        return {
            "t_ns": cur["t_ns"],
            "busy_pct": sum(valid) / len(valid) if valid else None,
            "busy": busy,
            "comp": {k: 100.0 * v / (dt * n) for k, v in comp.items()},
            "deep_n": cur["deep"][0] - prev["deep"][0],
            "deep_us": cur["deep"][1] - prev["deep"][1],
            "cg_ns": cur["cg"],
            "cg_pct": cg_pct,
            "legacy_cpu_pct": sum(lvalid) / len(lvalid) if lvalid else None,
            "legacy": legacy,
        }


def header(n_cpu, containers):
    return (["t_ns", "busy_pct"] + [f"busy{i}_pct" for i in range(n_cpu)]
            + ["user_pct", "system_pct", "softirq_pct", "iowait_pct", "deep_n", "deep_us"]
            + [c for n in containers for c in (f"cg_{n}_ns", f"cg_{n}_pct")]
            + [f"freq{i}_mhz" for i in range(n_cpu)]
            + ["temp_pkg_c", "legacy_cpu_pct"] + [f"legacy_cpu{i}_pct" for i in range(n_cpu)])


def row(v, n_cpu, containers):
    freqs = read_freqs(n_cpu)
    temp = read_temp_pkg()
    return ([v["t_ns"], fmt(v["busy_pct"])] + [fmt(x, 1) for x in v["busy"]]
            + [fmt(v["comp"][k]) for k in ("user", "system", "softirq", "iowait")]
            + [v["deep_n"], v["deep_us"]]
            + [x for n in containers for x in
               ("" if v["cg_ns"].get(n) is None else v["cg_ns"][n], fmt(v["cg_pct"].get(n), 3))]
            + [fmt(x, 0) for x in freqs]
            + [fmt(temp, 1), fmt(v["legacy_cpu_pct"])] + [fmt(x, 1) for x in v["legacy"]])


def selftest(args, n_cpu, containers):
    print(f"CPUs lógicas: {n_cpu} | USER_HZ: {CLK_TCK}")
    for cpu in range(n_cpu):
        sts = []
        for st in sorted(glob.glob(f"{CPU_SYS}/cpu{cpu}/cpuidle/state*")):
            try:
                name = open(st + "/name").read().strip()
                lat = int(open(st + "/latency").read())
                sts.append(f"{name}({lat}us{'*' if lat > args.lat_us else ''})")
            except (OSError, ValueError):
                pass
        print(f"  cpu{cpu} cpuidle: {' '.join(sts) or 'sem cpuidle'}")
    print(f"  * = profundo (despertar > {args.lat_us} us)")
    s = Sampler(n_cpu, args.lat_us, containers)
    for n in containers:
        p = s.cg._resolve(n)
        print(f"  contêiner {n}: {p or 'não encontrado/não está rodando'}")
    s.step()
    print("\nAmostras (exata vs. psutil antiga):")
    for _ in range(args.selftest_s):
        time.sleep(PERIOD_S)
        v = s.step()
        cg = " ".join(f"{n}={fmt(v['cg_pct'].get(n), 2)}%" for n in containers)
        print(f"  busy {fmt(v['busy_pct'])}% [{' '.join(fmt(x, 1) for x in v['busy'])}] | "
              f"legacy {fmt(v['legacy_cpu_pct'])}% | deep_n {v['deep_n']} | {cg}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--containers", default="",
                    help="nomes separados por vírgula (ex.: broker,subscriber,publisher,attacker)")
    ap.add_argument("--lat-us", type=int, default=int(os.getenv("LAT_US", "10")),
                    help="estados com despertar acima disso contam como profundos")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--selftest-s", type=int, default=5)
    args = ap.parse_args()

    n_cpu = psutil.cpu_count(logical=True)
    containers = [c for c in args.containers.split(",") if c]
    if args.selftest:
        return selftest(args, n_cpu, containers)
    if not args.out:
        ap.error("--out é obrigatório (exceto com --selftest)")

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    sampler = Sampler(n_cpu, args.lat_us, containers)
    sampler.step()            # referência
    n = 0
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header(n_cpu, containers))
        print(f"[host] coletando -> {args.out}", flush=True)
        next_t = time.monotonic() + PERIOD_S
        while not stop:
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            if stop:
                break
            next_t += PERIOD_S
            v = sampler.step()
            if v is None:
                continue
            w.writerow(row(v, n_cpu, containers))
            f.flush()
            n += 1
    print(f"[host] {n} amostras gravadas", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
