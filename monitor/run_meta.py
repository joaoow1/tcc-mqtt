#!/usr/bin/env python3
"""Grava os metadados de uma execução em data/raw/<RUN_ID>_meta.json.

Duas etapas, chamadas pelo run_scenario.sh:

  start  antes de subir os contêineres: parâmetros da execução, máquina,
         versões, commit do Git, governor, alimentação e processos que
         estavam usando CPU no host.
  end    antes de derrubar os contêineres: imagem e código de saída de
         cada contêiner, instantes das fases, governor e alimentação de
         novo (para detectar mudança durante a execução) e situação final.

Exemplos:
  python monitor/run_meta.py start --out data/raw/X_meta.json \
      --run-id X --scenario s1 --condition C0 --param RATE=10 --param QOS=1
  python monitor/run_meta.py end --out data/raw/X_meta.json \
      --phases data/raw/X_phases.csv --containers broker,subscriber,publisher \
      --status ok

Prova de energia (a partir de 07/10/2026): as duas etapas registram a
frequência mínima e máxima de cada CPU, se o bloqueio de repouso do
energia_fixa.sh está ativo (processo que mantém /dev/cpu_dma_latency aberto)
e os contadores do cpuidle de cada estado. A etapa end calcula quantas vezes
e por quanto tempo algum estado profundo (despertar > --lat-us) foi usado
durante a execução: com energia fixa, o esperado é zero.

Com --strict, a etapa start sai com código 3 se houver qualquer aviso:
governor diferente de 'performance', notebook fora da tomada ou, com
--energia fixa (padrão), frequência mínima diferente da máxima ou bloqueio de
repouso inativo. O run_scenario.sh usa --strict quando STRICT=1 (os lotes).
"""
import argparse
import csv
import glob
import json
import os
import platform
import socket
import subprocess
import sys
import time

import psutil

try:
    import docker
except ImportError:  # o coletor roda no .venv, que tem o SDK; isto é só defesa
    docker = None


# ---------------------------------------------------------------- utilidades

def read_file(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def parse_value(v):
    for conv in (int, float):
        try:
            return conv(v)
        except ValueError:
            pass
    return v


def docker_client():
    if docker is None:
        return None
    try:
        return docker.from_env(version="auto")
    except Exception:
        return None


# ---------------------------------------------------------------- coletas

def cpufreq_state():
    cpus = sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq"),
                  key=lambda p: int(p.split("/cpu")[2].split("/")[0]))
    return {
        "driver": read_file(cpus[0] + "/scaling_driver") if cpus else None,
        "governors": [read_file(p + "/scaling_governor") for p in cpus],
        "epp": [read_file(p + "/energy_performance_preference") for p in cpus],
        "max_khz": [read_file(p + "/scaling_max_freq") for p in cpus],
    }


def power_state():
    supplies = {}
    ac_online = None
    for p in sorted(glob.glob("/sys/class/power_supply/*")):
        name = os.path.basename(p)
        ptype = read_file(p + "/type")
        online = read_file(p + "/online")
        status = read_file(p + "/status")
        supplies[name] = {"type": ptype, "online": online, "status": status}
        if ptype == "Mains" and online is not None:
            ac_online = (ac_online or False) or online == "1"
    return {"ac_online": ac_online, "supplies": supplies}


def energy_state():
    """Frequências, bloqueio de repouso e contadores do cpuidle por CPU."""
    cpus = sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*"),
                  key=lambda p: int(p.rsplit("cpu", 1)[1]))
    idle = {}
    for c in cpus:
        states = []
        for st in sorted(glob.glob(c + "/cpuidle/state*")):
            states.append({
                "name": read_file(st + "/name"),
                "latency_us": parse_value(read_file(st + "/latency") or ""),
                "usage": parse_value(read_file(st + "/usage") or ""),
                "time_us": parse_value(read_file(st + "/time") or ""),
                "disable": parse_value(read_file(st + "/disable") or ""),
            })
        idle[os.path.basename(c)] = states
    # o energia_fixa.sh mantém o pedido de QoS com "python3 - /dev/cpu_dma_latency <us>"
    holder = run(["pgrep", "-f", "^python3? - /dev/cpu_dma_latency"])
    return {
        "min_khz": [parse_value(read_file(c + "/cpufreq/scaling_min_freq") or "") for c in cpus],
        "cpuinfo_max_khz": [parse_value(read_file(c + "/cpufreq/cpuinfo_max_freq") or "") for c in cpus],
        "qos_holder_active": bool(holder),
        "cpuidle": idle,
    }


def deep_idle_delta(start, end, lat_us):
    """Usos e tempo (us) em estados com despertar > lat_us entre dois retratos."""
    n = t = 0
    for cpu, states in (end or {}).get("cpuidle", {}).items():
        before = {s["name"]: s for s in (start or {}).get("cpuidle", {}).get(cpu, [])}
        for s in states:
            lat = s.get("latency_us")
            if not isinstance(lat, int) or lat <= lat_us:
                continue
            b = before.get(s["name"])
            if b is None:
                continue
            if isinstance(s.get("usage"), int) and isinstance(b.get("usage"), int):
                n += s["usage"] - b["usage"]
            if isinstance(s.get("time_us"), int) and isinstance(b.get("time_us"), int):
                t += s["time_us"] - b["time_us"]
    return {"deep_usage": n, "deep_time_us": t}


def energy_avisos(energy, mode):
    if mode != "fixa":
        return []
    avisos = []
    mins = set(energy["min_khz"])
    maxs = set(energy["cpuinfo_max_khz"])
    if not all(isinstance(x, int) for x in mins | maxs):
        avisos.append("frequências da CPU não lidas (cpufreq ausente?)")
    elif len(mins) != 1 or mins != maxs:
        avisos.append(f"frequência mínima {sorted(mins)} diferente da máxima {sorted(maxs)} "
                      "(rode: sudo ./scripts/energia_fixa.sh)")
    if not energy["qos_holder_active"]:
        avisos.append("bloqueio de repouso profundo inativo (rode: sudo ./scripts/energia_fixa.sh)")
    return avisos


def busy_processes(window_s=1.0, threshold=1.0):
    """Processos do host acima de `threshold` % de CPU numa janela curta."""
    procs = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            p.cpu_percent(None)
            procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    time.sleep(window_s)
    busy = []
    for p in procs:
        try:
            pct = p.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if pct >= threshold:
            busy.append({"pid": p.info["pid"], "name": p.info["name"], "cpu_pct": round(pct, 1)})
    return sorted(busy, key=lambda d: -d["cpu_pct"])


def cpu_model():
    for line in (read_file("/proc/cpuinfo") or "").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return None


def software_versions(client):
    v = {
        "kernel": platform.release(),
        "python_host": platform.python_version(),
        "psutil": psutil.__version__,
        "docker_sdk": getattr(docker, "__version__", None),
        "compose": run(["docker", "compose", "version", "--short"]),
        "docker": None,
        "containerd": None,
    }
    if client is not None:
        try:
            info = client.version()
            v["docker"] = info.get("Version")
            for c in info.get("Components", []):
                if c.get("Name", "").lower() == "containerd":
                    v["containerd"] = c.get("Version")
        except Exception:
            pass
    return v


def git_state():
    commit = run(["git", "rev-parse", "--verify", "-q", "HEAD"]) or None
    try:  # sem strip(): o formato "XY caminho" começa com espaço
        porcelain = subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                                   text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        porcelain = ""
    dirty_files = [l[3:] for l in porcelain.splitlines() if l.strip()]
    return {"commit": commit, "dirty": bool(dirty_files), "dirty_files": dirty_files}


def container_info(client, names):
    out = {}
    for name in names:
        if client is None:
            out[name] = None
            continue
        try:
            c = client.containers.get(name)
            attrs = c.attrs
            out[name] = {
                "image_id": attrs.get("Image"),
                "image_ref": attrs.get("Config", {}).get("Image"),
                "exit_code": attrs.get("State", {}).get("ExitCode"),
                "oom_killed": attrs.get("State", {}).get("OOMKilled"),
                "status": attrs.get("State", {}).get("Status"),
                "started_at": attrs.get("State", {}).get("StartedAt"),
                "finished_at": attrs.get("State", {}).get("FinishedAt"),
                "cpuset_cpus": attrs.get("HostConfig", {}).get("CpusetCpus"),
            }
        except Exception as e:
            out[name] = {"erro": f"{type(e).__name__}: {e}"}
    return out


def read_phases(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, newline="") as f:
        return [{"phase": r["phase"], "t_ns": int(r["t_ns"])} for r in csv.DictReader(f)]


def check_conditions(cpufreq, power):
    avisos = []
    govs = set(g for g in cpufreq["governors"] if g)
    if govs != {"performance"}:
        avisos.append(f"governor {','.join(sorted(govs)) or 'desconhecido'} (esperado: performance)")
    if power["ac_online"] is False:
        avisos.append("notebook fora da tomada")
    elif power["ac_online"] is None:
        avisos.append("alimentação desconhecida")
    return avisos


# ---------------------------------------------------------------- etapas

def cmd_start(args):
    client = docker_client()
    cpufreq = cpufreq_state()
    power = power_state()
    meta = {
        "schema": 2,
        "run_id": args.run_id,
        "scenario": args.scenario,
        "condition": args.condition,
        "created_ns": time.time_ns(),
        "params": {k: parse_value(v) for k, v in (p.split("=", 1) for p in args.param)},
        "host": {
            "hostname": socket.gethostname(),
            "cpu_model": cpu_model(),
            "logical_cpus": psutil.cpu_count(logical=True),
            "physical_cpus": psutil.cpu_count(logical=False),
            "mem_total_bytes": psutil.virtual_memory().total,
        },
        "software": software_versions(client),
        "git": git_state(),
        "cpufreq_start": cpufreq,
        "power_start": power,
        "energy_mode": args.energia,
        "lat_us": args.lat_us,
        "energy_start": energy_state(),
        "busy_processes_start": busy_processes(),
    }
    avisos = check_conditions(cpufreq, power) + energy_avisos(meta["energy_start"], args.energia)
    meta["avisos_start"] = avisos
    with open(args.out, "w") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    for a in avisos:
        print(f"[meta] AVISO: {a}", file=sys.stderr, flush=True)
    for p in meta["busy_processes_start"][:5]:
        print(f"[meta] processo ativo no host: {p['name']} ({p['cpu_pct']}% CPU)", file=sys.stderr, flush=True)
    if meta["git"]["dirty"]:
        print(f"[meta] AVISO: alterações não commitadas: {', '.join(meta['git']['dirty_files'])}",
              file=sys.stderr, flush=True)
    if args.strict and avisos:
        return 3
    return 0


def cmd_end(args):
    with open(args.out) as f:
        meta = json.load(f)
    client = docker_client()
    names = [n for n in args.containers.split(",") if n] if args.containers else []
    cpufreq = cpufreq_state()
    power = power_state()
    energy = energy_state()
    mode = meta.get("energy_mode", "fixa")
    lat_us = meta.get("lat_us", 10)
    deep = deep_idle_delta(meta.get("energy_start"), energy, lat_us)
    avisos = check_conditions(cpufreq, power) + energy_avisos(energy, mode)
    if mode == "fixa" and deep["deep_usage"] > 0:
        avisos.append(f"repouso profundo usado {deep['deep_usage']} vezes durante a execução "
                      f"({deep['deep_time_us']} us)")
    meta["end"] = {
        "finished_ns": time.time_ns(),
        "status": args.status,
        "phases": read_phases(args.phases),
        "containers": container_info(client, names),
        "cpufreq_end": cpufreq,
        "power_end": power,
        "energy_end": energy,
        "deep_idle": deep,
        "avisos_end": avisos,
    }
    for a in avisos:
        print(f"[meta] AVISO (fim): {a}", file=sys.stderr, flush=True)
    tmp = args.out + ".tmp"
    with open(tmp, "w") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    os.replace(tmp, args.out)
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("start")
    s.add_argument("--out", required=True)
    s.add_argument("--run-id", required=True)
    s.add_argument("--scenario", required=True)
    s.add_argument("--condition", required=True)
    s.add_argument("--param", action="append", default=[], help="KEY=VALUE, repetível")
    s.add_argument("--strict", action="store_true")
    s.add_argument("--energia", choices=["fixa", "padrao"], default="fixa",
                   help="fixa: exige frequência fixa e bloqueio de repouso (avisos/--strict)")
    s.add_argument("--lat-us", type=int, default=10,
                   help="estados com despertar acima disso contam como profundos")

    e = sub.add_parser("end")
    e.add_argument("--out", required=True)
    e.add_argument("--phases")
    e.add_argument("--containers", default="")
    e.add_argument("--status", default="ok")

    args = ap.parse_args()
    return cmd_start(args) if args.cmd == "start" else cmd_end(args)


if __name__ == "__main__":
    sys.exit(main())
