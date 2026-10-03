"""Publicador de carga legítima.

Publica mensagens a uma taxa fixa. Cada mensagem leva no payload:
  - seq: número de sequência (permite calcular perda e duplicação)
  - t_pub_ns: instante de envio em nanossegundos (permite calcular latência)
  - pad: preenchimento para atingir o tamanho de payload configurado

Cada envio é registrado em <RUN_ID>_pub.csv, usado depois para calcular a
taxa de envio e a perda (enviadas x recebidas). Colunas:
  - seq, t_pub_ns: como no payload
  - rc: retorno do publish() (0 = entrou na fila do cliente Paho; NÃO indica
        que a mensagem foi enviada nem confirmada)
  - mid: identificador MQTT da mensagem (16 bits, reutilizado após 65535)
  - t_ack_ns: instante da confirmação. QoS 1: chegada do PUBACK do broker.
        QoS 0: instante em que o pacote foi escrito no socket (não há PUBACK).
        Vazio se a confirmação não chegou até o fim da execução.

Os registros ficam em memória e o CSV é gravado só no final, como no
assinante, para que a escrita em disco não interfira nas medições.

Todos os parâmetros vêm de variáveis de ambiente (definidas no docker-compose.yml).

Duração: se STOP_AT_NS estiver definido (instante absoluto, relógio do host,
calculado pelo run_scenario.sh), publica até esse instante; senão, publica
RATE x DURATION mensagens (uso manual e execuções antigas).
"""
import csv
import json
import math
import os
import sys
import threading
import time
from collections import defaultdict, deque

import paho.mqtt.client as mqtt

BROKER_HOST = os.getenv("BROKER_HOST", "broker")
BROKER_PORT = int(os.getenv("BROKER_PORT", "1883"))
TOPIC = os.getenv("TOPIC", "tcc/carga")
QOS = int(os.getenv("QOS", "1"))
RATE = float(os.getenv("RATE", "10"))                  # mensagens por segundo
DURATION = float(os.getenv("DURATION", "30"))          # segundos publicando
PAYLOAD_SIZE = int(os.getenv("PAYLOAD_SIZE", "128"))   # bytes (aproximado)
START_DELAY = float(os.getenv("START_DELAY", "5"))     # espera o assinante estar pronto
CLIENT_ID = os.getenv("CLIENT_ID", "pub-1")
RUN_ID = os.getenv("RUN_ID", "teste")
OUT_DIR = os.getenv("OUT_DIR", "/data")
ACK_TIMEOUT = float(os.getenv("ACK_TIMEOUT", "10"))    # espera máx. por PUBACKs pendentes no fim
STOP_AT_NS = int(os.getenv("STOP_AT_NS") or 0)         # fim absoluto da carga (0 = usar DURATION)

# Segurança (definidas pelo docker-compose conforme o cenário)
USE_TLS = os.getenv("USE_TLS", "0") == "1"
USE_AUTH = os.getenv("USE_AUTH", "0") == "1"
CA_CERT = os.getenv("CA_CERT", "/certs/ca.crt")
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASS = os.getenv("MQTT_PASS", "")

connected = threading.Event()

# (mid, t_ack_ns) na ordem de chegada; preenchida pela thread de rede do Paho.
acks = []


def on_publish(client, userdata, mid, reason_code, properties):
    """QoS 1: PUBACK recebido. QoS 0: pacote escrito no socket.

    Só registra o instante; a associação mid -> seq é feita no fim (match_acks).
    Não usar lock aqui: o Paho 2.1 chama on_publish segurando um mutex interno
    (_out_message_mutex) que o publish() da thread principal também usa, então
    um lock compartilhado entre os dois causaria deadlock. list.append é atômico.
    """
    acks.append((mid, time.time_ns()))


def match_acks(sent, acks):
    """Associa cada confirmação ao envio correspondente.

    sent: lista de (seq, t_pub_ns, rc, mid) na ordem de envio.
    O mid tem 16 bits e é reutilizado após 65535 envios. Para cada mid, a
    confirmação do k-ésimo envio com esse mid é a primeira confirmação desse
    mid que chegou depois do envio e antes do próximo envio com o mesmo mid.
    Confirmação fora dessa janela fica sem par (conservador: conta como não
    confirmada).
    """
    ack_by_mid = defaultdict(deque)
    for mid, t in acks:
        ack_by_mid[mid].append(t)
    sent_by_mid = defaultdict(list)
    for i, row in enumerate(sent):
        sent_by_mid[row[3]].append(i)

    t_ack = [None] * len(sent)
    for mid, idxs in sent_by_mid.items():
        q = ack_by_mid.get(mid, deque())
        for j, i in enumerate(idxs):
            t_pub = sent[i][1]
            t_next = sent[idxs[j + 1]][1] if j + 1 < len(idxs) else math.inf
            while q and q[0] < t_pub:
                q.popleft()
            if q and q[0] < t_next:
                t_ack[i] = q.popleft()
    return t_ack


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"[pub] conexão recusada: {reason_code}", flush=True)
    else:
        sock = client.socket()
        tls = ""
        if sock is not None and hasattr(sock, "version"):
            cipher = sock.cipher()
            tls = f" | TLS {sock.version()} {cipher[0] if cipher else ''}"
        print(f"[pub] conectado ao broker{tls}", flush=True)
        connected.set()


def build_payload(seq):
    """Monta o payload JSON com timestamp e preenchimento até PAYLOAD_SIZE."""
    t_pub_ns = time.time_ns()
    msg = {"seq": seq, "t_pub_ns": t_pub_ns, "pad": ""}
    base = len(json.dumps(msg, separators=(",", ":")))
    msg["pad"] = "x" * max(0, PAYLOAD_SIZE - base)
    return json.dumps(msg, separators=(",", ":")), t_pub_ns


def connect_with_retry(client, attempts=30):
    """O contêiner do cliente pode subir antes do broker; tenta por até ~30 s."""
    last_err = None  # ssl.SSLError é subclasse de OSError: imprimir, não descartar
    for _ in range(attempts):
        try:
            client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
            return True
        except OSError as e:
            last_err = e
            time.sleep(1)
    print(f"[pub] último erro de conexão: {last_err!r}", flush=True)
    return False


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    # paho-mqtt 2.x exige informar a versão da API de callbacks
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    if USE_AUTH:
        client.username_pw_set(MQTT_USER, MQTT_PASS)
    if USE_TLS:
        # confia na CA do experimento; autenticação apenas do servidor
        client.tls_set(ca_certs=CA_CERT)
    client.on_connect = on_connect
    client.on_publish = on_publish

    if not connect_with_retry(client):
        print("[pub] broker inacessível", flush=True)
        sys.exit(1)
    client.loop_start()
    if not connected.wait(timeout=30):
        print("[pub] timeout aguardando CONNACK", flush=True)
        sys.exit(1)

    time.sleep(START_DELAY)

    out_path = os.path.join(OUT_DIR, f"{RUN_ID}_pub.csv")
    interval = 1.0 / RATE
    if STOP_AT_NS:
        remaining = (STOP_AT_NS - time.time_ns()) / 1e9
        print(f"[pub] publicando a {RATE} msg/s até o fim da execução (~{remaining:.0f} s; "
              f"QoS {QOS}, ~{PAYLOAD_SIZE} B)", flush=True)
    else:
        limit = int(RATE * DURATION)
        print(f"[pub] publicando {limit} mensagens a {RATE} msg/s (QoS {QOS}, ~{PAYLOAD_SIZE} B)", flush=True)

    sent = []  # (seq, t_pub_ns, rc, mid), em memória durante a medição
    seq = 0
    next_t = time.perf_counter()
    while True:
        if STOP_AT_NS:
            if time.time_ns() >= STOP_AT_NS:
                break
        elif seq >= limit:
            break
        payload, t_pub_ns = build_payload(seq)
        info = client.publish(TOPIC, payload, qos=QOS)
        sent.append((seq, t_pub_ns, info.rc, info.mid))
        seq += 1
        # controle de taxa: agenda o próximo envio em relação ao anterior
        next_t += interval
        wait = next_t - time.perf_counter()
        if wait > 0:
            time.sleep(wait)
    total = len(sent)

    # espera as confirmações pendentes (substitui o sleep fixo de 2 s)
    deadline = time.monotonic() + ACK_TIMEOUT
    while len(acks) < total and time.monotonic() < deadline:
        time.sleep(0.05)
    client.disconnect()
    client.loop_stop()

    t_ack = match_acks(sent, list(acks))
    confirmed = sum(t is not None for t in t_ack)
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "t_pub_ns", "rc", "mid", "t_ack_ns"])
        for (seq, t_pub_ns, rc, mid), t in zip(sent, t_ack):
            writer.writerow([seq, t_pub_ns, rc, mid, "" if t is None else t])

    kind = "PUBACK" if QOS > 0 else "escritas no socket"
    print(f"[pub] confirmadas ({kind}): {confirmed}/{total}", flush=True)
    if confirmed < total:
        print(f"[pub] AVISO: {total - confirmed} mensagens sem confirmação", flush=True)
    print(f"[pub] concluído -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
