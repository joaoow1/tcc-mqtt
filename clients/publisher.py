"""Publicador de carga legítima.

Publica mensagens a uma taxa fixa. Cada mensagem leva no payload:
  - seq: número de sequência (permite calcular perda e duplicação)
  - t_pub_ns: instante de envio em nanossegundos (permite calcular latência)
  - pad: preenchimento para atingir o tamanho de payload configurado

Cada envio também é registrado em <RUN_ID>_pub.csv, usado depois para
calcular a taxa de envio e a perda (enviadas x recebidas).

Todos os parâmetros vêm de variáveis de ambiente (definidas no docker-compose.yml).
"""
import csv
import json
import os
import sys
import threading
import time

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

# Segurança (definidas pelo docker-compose conforme o cenário)
USE_TLS = os.getenv("USE_TLS", "0") == "1"
USE_AUTH = os.getenv("USE_AUTH", "0") == "1"
CA_CERT = os.getenv("CA_CERT", "/certs/ca.crt")
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASS = os.getenv("MQTT_PASS", "")

connected = threading.Event()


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
    total = int(RATE * DURATION)
    print(f"[pub] publicando {total} mensagens a {RATE} msg/s (QoS {QOS}, ~{PAYLOAD_SIZE} B)", flush=True)

    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "t_pub_ns", "rc"])
        next_t = time.perf_counter()
        for seq in range(total):
            payload, t_pub_ns = build_payload(seq)
            info = client.publish(TOPIC, payload, qos=QOS)
            writer.writerow([seq, t_pub_ns, info.rc])
            # controle de taxa: agenda o próximo envio em relação ao anterior
            next_t += interval
            wait = next_t - time.perf_counter()
            if wait > 0:
                time.sleep(wait)

    time.sleep(2)  # tempo para confirmar mensagens QoS 1 ainda pendentes
    client.disconnect()
    client.loop_stop()
    print(f"[pub] concluído -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
