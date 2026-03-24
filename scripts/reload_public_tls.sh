#!/usr/bin/env bash
set -euo pipefail

usage() {
    printf 'Usage: %s /etc/letsencrypt/live/mqtt.example.com
' "$0" >&2
}

if [[ $# -ne 1 ]]; then
    usage
    exit 64
fi

if [[ $(id -u) -ne 0 ]]; then
    printf 'Run this script as root so it can read Certbot files, adjust ownership, and reload services.
' >&2
    exit 1
fi

mqtt_live_dir=${1%/}
fullchain_src="${mqtt_live_dir}/fullchain.pem"
privkey_src="${mqtt_live_dir}/privkey.pem"

for path in "$fullchain_src" "$privkey_src"; do
    if [[ ! -s "$path" ]]; then
        printf 'Missing required certificate file: %s
' "$path" >&2
        exit 1
    fi
done

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(cd -- "${script_dir}/.." && pwd)
target_ca_dir="${project_dir}/certs/production/ca"
target_server_dir="${project_dir}/certs/production/server"

install -d -m 0750 "$target_ca_dir" "$target_server_dir"
install -m 0640 "$fullchain_src" "${target_server_dir}/fullchain.pem"
install -m 0640 "$privkey_src" "${target_server_dir}/privkey.pem"

if [[ ! -e "${target_ca_dir}/ca.crt" ]]; then
    : > "${target_ca_dir}/ca.crt"
    chmod 0640 "${target_ca_dir}/ca.crt"
fi

mapfile -t emqx_ids < <(docker run --rm --entrypoint sh emqx/emqx:5.8 -c 'id -u emqx && id -g emqx')
if [[ ${#emqx_ids[@]} -ne 2 ]]; then
    printf 'Unable to determine the emqx container uid/gid.
' >&2
    exit 1
fi

chown "${emqx_ids[0]}:${emqx_ids[1]}"     "$target_ca_dir"     "$target_server_dir"     "${target_ca_dir}/ca.crt"     "${target_server_dir}/fullchain.pem"     "${target_server_dir}/privkey.pem"

if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files nginx.service >/dev/null 2>&1; then
    systemctl reload nginx
elif command -v nginx >/dev/null 2>&1; then
    nginx -s reload
else
    printf 'Warning: nginx reload skipped because neither systemctl nor nginx was available.
' >&2
fi

docker compose -f "${project_dir}/docker-compose.yml" restart emqx

printf 'Installed MQTT broker certificate files into %s and restarted EMQX.
' "$target_server_dir"
