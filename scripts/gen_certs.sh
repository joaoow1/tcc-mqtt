#!/usr/bin/env bash
# Gera os certificados TLS para os cenários (iii) e (iv).
#
# Cria uma Autoridade Certificadora (CA) própria e um certificado de servidor
# assinado por ela, ambos com chave RSA 2048. O cliente confia na CA; o servidor
# apresenta seu certificado no handshake (autenticação apenas do servidor).
#
# Uso:
#   ~/tcc-mqtt/scripts/gen_certs.sh            # recusa se já houver certificados
#   FORCE=1 ~/tcc-mqtt/scripts/gen_certs.sh    # regenera (não fazer no meio da coleta)
#
# Arquivos gerados em certs/:
#   ca.crt      -> certificado da CA (vai para o cliente e para o broker)
#   ca.key      -> chave privada da CA (NÃO versionar)
#   server.crt  -> certificado do broker
#   server.key  -> chave privada do broker (NÃO versionar)
#
# CN e SAN do servidor = "broker": é o nome do serviço no docker-compose, o mesmo
# host que os clientes usam para conectar, então o nome bate na verificação TLS.
#
# Permissões: as chaves ficam com modo 600 e dono do usuário que rodou o script.
# O broker roda no contêiner com o mesmo UID do host (user: "1000:1000" no
# docker-compose.yml), por isso consegue ler a chave sem torná-la pública.

set -euo pipefail

CERT_DIR="$(cd "$(dirname "$0")/.." && pwd)/certs"
mkdir -p "$CERT_DIR"
cd "$CERT_DIR"

if [ ! -w . ]; then
  echo "[certs] sem permissão de escrita em $CERT_DIR (dono: $(stat -c %U .))." >&2
  echo "        Provavelmente criada pelo Docker como root. Rode: sudo chown -R $USER:$USER $CERT_DIR" >&2
  exit 1
fi

if [ -e server.crt ] && [ "${FORCE:-0}" != "1" ]; then
  echo "[certs] já existem certificados em $CERT_DIR. Use FORCE=1 para regenerar." >&2
  exit 1
fi

DAYS=825          # validade suficiente para todo o TCC
CN_SERVER="broker"

echo "[certs] gerando CA (RSA 2048)..."
openssl genrsa -out ca.key 2048
openssl req -new -x509 -days "$DAYS" -sha256 -key ca.key -out ca.crt \
  -subj "/C=BR/ST=RS/O=TCC MQTT/CN=TCC-CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -addext "subjectKeyIdentifier=hash"

echo "[certs] gerando certificado do servidor (RSA 2048, CN=${CN_SERVER})..."
openssl genrsa -out server.key 2048
openssl req -new -key server.key -out server.csr \
  -subj "/C=BR/ST=RS/O=TCC MQTT/CN=${CN_SERVER}"

# Extensões do certificado do servidor. O SAN é o que a verificação de nome usa;
# as demais evitam recusa por verificadores estritos (ex.: Python >= 3.13).
cat > server.ext << EXT
subjectAltName = DNS:${CN_SERVER}
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid, issuer
EXT

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days "$DAYS" -sha256 -extfile server.ext -out server.crt

rm -f server.csr server.ext ca.srl

chmod 644 ca.crt server.crt
chmod 600 ca.key server.key

echo "[certs] conferindo a cadeia:"
openssl verify -CAfile ca.crt server.crt

echo "[certs] concluído:"
ls -l ca.crt ca.key server.crt server.key
