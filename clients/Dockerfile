# Imagem dos clientes MQTT (publicador e assinante)
FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# --chmod garante leitura pelo UID 1000 (user do compose) mesmo que os
# arquivos no host estejam com modo 600
COPY --chmod=644 publisher.py subscriber.py ./

# saída do print aparece imediatamente no docker compose logs
ENV PYTHONUNBUFFERED=1
