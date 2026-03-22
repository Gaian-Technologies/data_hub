#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${ROOT_DIR}/certs/generated"
SERVER_NAME="${1:-localhost}"

shift || true

if [[ "$#" -eq 0 ]]; then
  CLIENT_NAMES=("data_hub" "site_alpha")
else
  CLIENT_NAMES=("$@")
fi

mkdir -p "${OUT_DIR}/ca" "${OUT_DIR}/server" "${OUT_DIR}/clients"

openssl genrsa -out "${OUT_DIR}/ca/ca.key" 4096
openssl req -x509 -new -nodes \
  -key "${OUT_DIR}/ca/ca.key" \
  -sha256 \
  -days 3650 \
  -subj "/CN=ha-telemetry-dev-ca" \
  -out "${OUT_DIR}/ca/ca.crt"

SERVER_CSR_CONFIG="${OUT_DIR}/server/server.cnf"
cat > "${SERVER_CSR_CONFIG}" <<EOF_SERVER
[ req ]
default_bits = 4096
prompt = no
default_md = sha256
distinguished_name = dn
req_extensions = req_ext

[ dn ]
CN = ${SERVER_NAME}

[ req_ext ]
subjectAltName = @alt_names
extendedKeyUsage = serverAuth

[ alt_names ]
DNS.1 = ${SERVER_NAME}
DNS.2 = localhost
IP.1 = 127.0.0.1
EOF_SERVER

openssl genrsa -out "${OUT_DIR}/server/server.key" 4096
openssl req -new \
  -key "${OUT_DIR}/server/server.key" \
  -out "${OUT_DIR}/server/server.csr" \
  -config "${SERVER_CSR_CONFIG}"
openssl x509 -req \
  -in "${OUT_DIR}/server/server.csr" \
  -CA "${OUT_DIR}/ca/ca.crt" \
  -CAkey "${OUT_DIR}/ca/ca.key" \
  -CAcreateserial \
  -out "${OUT_DIR}/server/server.crt" \
  -days 825 \
  -sha256 \
  -extensions req_ext \
  -extfile "${SERVER_CSR_CONFIG}"

for client_name in "${CLIENT_NAMES[@]}"; do
  CLIENT_DIR="${OUT_DIR}/clients/${client_name}"
  CLIENT_CSR_CONFIG="${CLIENT_DIR}/client.cnf"

  mkdir -p "${CLIENT_DIR}"

  cat > "${CLIENT_CSR_CONFIG}" <<EOF_CLIENT
[ req ]
default_bits = 4096
prompt = no
default_md = sha256
distinguished_name = dn
req_extensions = req_ext

[ dn ]
CN = ${client_name}

[ req_ext ]
extendedKeyUsage = clientAuth
EOF_CLIENT

  openssl genrsa -out "${CLIENT_DIR}/client.key" 4096
  openssl req -new \
    -key "${CLIENT_DIR}/client.key" \
    -out "${CLIENT_DIR}/client.csr" \
    -config "${CLIENT_CSR_CONFIG}"
  openssl x509 -req \
    -in "${CLIENT_DIR}/client.csr" \
    -CA "${OUT_DIR}/ca/ca.crt" \
    -CAkey "${OUT_DIR}/ca/ca.key" \
    -CAcreateserial \
    -out "${CLIENT_DIR}/client.crt" \
    -days 825 \
    -sha256 \
    -extensions req_ext \
    -extfile "${CLIENT_CSR_CONFIG}"
done

find "${OUT_DIR}" -type f \( -name '*.cnf' -o -name '*.csr' -o -name '*.srl' \) -delete

printf '\nGenerated certificates in %s\n' "${OUT_DIR}"
printf 'Server certificate CN/SAN: %s\n' "${SERVER_NAME}"
printf 'Client certificate CNs:\n'
for client_name in "${CLIENT_NAMES[@]}"; do
  printf '  - %s\n' "${client_name}"
done
