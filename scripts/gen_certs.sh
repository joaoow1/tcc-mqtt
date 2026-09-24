#!/usr/bin/env bash
# Gera os certificados TLS para os cenários (iii) e (iv).
#
# Cria uma Autoridade Certificadora (CA) própria e um certificado de servidor
# assinado por ela, ambos com chave RSA 2048. O cliente confia na CA; o servidor
# apresenta seu certificado no handshake (autenticação apenas do servidor).
#
# Uso:
#   ~/tcc-mqtt/scripts/gen_certs.sh
#
# Arquivos gerados em certs/:
#   ca.crt      -> certificado da CA (vai para o cliente e para o broker)
#   ca.key      -> chave privada da CA (NÃO versionar)
#   server.crt  -> certificado do broker
#   server.key  -> chave privada do broker (NÃO versionar)
#
# CN do servidor = "broker": é o nome do serviço no docker-compose, o mesmo
# host que os clientes usam para conectar, então o nome bate na verificação TLS.

set -euo pipefail
cd "$(dirname "$0")/../certs"

DAYS=825          # validade suficiente para todo o TCC
CN_SERVER="broker"

echo "[certs] gerando CA (RSA 2048)..."
openssl genrsa -out ca.key 2048
openssl req -new -x509 -days "$DAYS" -key ca.key -out ca.crt \
  -subj "/C=BR/ST=RS/O=TCC MQTT/CN=TCC-CA"

echo "[certs] gerando certificado do servidor (RSA 2048, CN=${CN_SERVER})..."
openssl genrsa -out server.key 2048
openssl req -new -key server.key -out server.csr \
  -subj "/C=BR/ST=RS/O=TCC MQTT/CN=${CN_SERVER}"

# subjectAltName com o nome do serviço: exigido pela verificação TLS moderna
cat > server.ext << EXT
subjectAltName = DNS:${CN_SERVER}
EXT

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days "$DAYS" -sha256 -extfile server.ext -out server.crt

rm -f server.csr server.ext ca.srl

# o broker roda como usuário mosquitto (UID 1883) dentro do contêiner e
# precisa conseguir ler a chave
chmod 644 ca.crt server.crt
chmod 640 ca.key server.key

echo "[certs] concluído:"
ls -l ca.crt ca.key server.crt server.key
