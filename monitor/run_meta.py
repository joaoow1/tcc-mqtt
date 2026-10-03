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

Com --strict, a etapa start sai com código 3 se o governor não for
'performance' em todas as CPUs ou se o notebook não estiver na tomada.
O run_scenario.sh não usa --strict (só avisa); o script de lote usará.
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
        "schema": 1,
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
        "busy_processes_start": busy_processes(),
    }
    avisos = check_conditions(cpufreq, power)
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
    meta["end"] = {
        "finished_ns": time.time_ns(),
        "status": args.status,
        "phases": read_phases(args.phases),
        "containers": container_info(client, names),
        "cpufreq_end": cpufreq,
        "power_end": power,
        "avisos_end": check_conditions(cpufreq, power),
    }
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

    e = sub.add_parser("end")
    e.add_argument("--out", required=True)
    e.add_argument("--phases")
    e.add_argument("--containers", default="")
    e.add_argument("--status", default="ok")

    args = ap.parse_args()
    return cmd_start(args) if args.cmd == "start" else cmd_end(args)


if __name__ == "__main__":
    sys.exit(main())
