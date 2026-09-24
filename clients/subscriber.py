"""Assinante de carga legítima.

Assina o tópico, lê seq e t_pub_ns de cada mensagem e registra o instante
de recebimento. Ao final grava <RUN_ID>_sub.csv com a latência de cada mensagem.

Os registros ficam em memória durante a execução e são gravados só no fim,
para que escrita em disco não interfira no tempo de recebimento.
"""
import csv
import json
import os
import sys
import time

import paho.mqtt.client as mqtt

BROKER_HOST = os.getenv("BROKER_HOST", "broker")
BROKER_PORT = int(os.getenv("BROKER_PORT", "1883"))
TOPIC = os.getenv("TOPIC", "tcc/carga")
QOS = int(os.getenv("QOS", "1"))
LISTEN_TIME = float(os.getenv("LISTEN_TIME", "45"))  # segundos escutando
CLIENT_ID = os.getenv("CLIENT_ID", "sub-1")
RUN_ID = os.getenv("RUN_ID", "teste")
OUT_DIR = os.getenv("OUT_DIR", "/data")

# Segurança (definidas pelo docker-compose conforme o cenário)
USE_TLS = os.getenv("USE_TLS", "0") == "1"
USE_AUTH = os.getenv("USE_AUTH", "0") == "1"
CA_CERT = os.getenv("CA_CERT", "/certs/ca.crt")
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASS = os.getenv("MQTT_PASS", "")

received = []  # tuplas (seq, t_pub_ns, t_recv_ns)


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"[sub] conexão recusada: {reason_code}", flush=True)
        return
    # assinar dentro do on_connect garante nova assinatura se houver reconexão
    client.subscribe(TOPIC, qos=QOS)
    print(f"[sub] conectado e assinando '{TOPIC}'", flush=True)


def on_message(client, userdata, msg):
    t_recv_ns = time.time_ns()  # primeira coisa: registrar o instante de chegada
    try:
        data = json.loads(msg.payload)
        received.append((data["seq"], data["t_pub_ns"], t_recv_ns))
    except (ValueError, KeyError):
        pass  # mensagem fora do formato esperado (ex.: tráfego do atacante)


def connect_with_retry(client, attempts=30):
    for _ in range(attempts):
        try:
            client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
            return True
        except OSError:
            time.sleep(1)
    return False


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    if USE_AUTH:
        client.username_pw_set(MQTT_USER, MQTT_PASS)
    if USE_TLS:
        # confia na CA do experimento; autenticação apenas do servidor
        client.tls_set(ca_certs=CA_CERT)
    client.on_connect = on_connect
    client.on_message = on_message

    if not connect_with_retry(client):
        print("[sub] broker inacessível", flush=True)
        sys.exit(1)
    client.loop_start()

    time.sleep(LISTEN_TIME)

    client.disconnect()
    client.loop_stop()

    out_path = os.path.join(OUT_DIR, f"{RUN_ID}_sub.csv")
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "t_pub_ns", "t_recv_ns", "latency_ms"])
        for seq, t_pub, t_recv in received:
            writer.writerow([seq, t_pub, t_recv, (t_recv - t_pub) / 1e6])
    print(f"[sub] {len(received)} mensagens recebidas -> {out_path}", flush=True)


if __name__ == "__main__":
    main()
