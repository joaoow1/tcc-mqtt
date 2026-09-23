# Imagem dos clientes MQTT (publicador e assinante)
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY publisher.py subscriber.py ./

# saída do print aparece imediatamente no docker compose logs
ENV PYTHONUNBUFFERED=1
