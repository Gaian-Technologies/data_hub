# Host Nginx + Certbot + Route 53 Runbook

This runbook is the operator path for the public self-hosted deployment.
It is written to be reproducible on a fresh Ubuntu host that will run the current Docker Compose stack from this repo locally.

The documented host-side components are:

- Nginx installed from Ubuntu packages
- a dedicated Python virtual environment for `certbot` and `certbot-dns-route53`
- AWS shared credentials stored in `~/.aws/credentials`
- `hub.<domain>` for the API
- `mqtt.<domain>` for the broker

If the host already has other web servers, reverse proxies, or Certbot packages installed, do not assume they are usable for this deployment.
Either remove the conflicting services or isolate this deployment from them before continuing.

Use this alongside
[`docs/public-self-hosted-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/public-self-hosted-deployment.md).

## Architecture Summary

This host-side architecture is used because the current `data_hub` system exposes two different public protocols:

- HTTPS for Home Assistant enrollment against the Hub API
- MQTT over TLS for the ongoing telemetry and command channel

This repo keeps the Hub API itself bound to `127.0.0.1:8000`, so a host reverse proxy is the cleanest way to publish it on `https://hub.<domain>` without exposing the backend port directly.
EMQX already terminates MQTT TLS itself, so the broker can stay separate on `mqtt.<domain>:8883`.

Each host-side component has a narrow role:

- Nginx publishes `hub.<domain>:443` and proxies only the public Hub API paths to `127.0.0.1:8000`
- Certbot obtains and renews publicly trusted TLS certificates
- the Route 53 DNS plugin lets Certbot complete ACME DNS-01 validation without opening port `80`
- Route 53 provides the public DNS names that point at the local machine

This shape was chosen because it fits the current codebase, keeps the public API and broker clearly separated, and minimizes public exposure to only `443` and `8883`.

## 1. Host Package Install And DNS Prep

On a fresh Ubuntu host, install the required packages first:

```bash
sudo apt update
sudo apt install -y nginx python3 python3-venv
```

Create a dedicated Certbot virtual environment for this deployment.
This runbook intentionally does not rely on the distro `certbot` package, because host Python and OpenSSL drift can break it.

```bash
sudo mkdir -p /opt/certbot-route53
sudo chown "$USER":"$USER" /opt/certbot-route53
python3 -m venv /opt/certbot-route53
/opt/certbot-route53/bin/pip install --upgrade pip
/opt/certbot-route53/bin/pip install certbot certbot-dns-route53
```

If the host already has another service bound to `80/tcp` or `443/tcp`, stop and remove that conflict before enabling the final Nginx site for this deployment.

In Route 53:

- create an `A` record for `hub.<domain>` to your public IPv4
- create an `A` record for `mqtt.<domain>` to your public IPv4
- use a low TTL during initial testing
- do not publish `AAAA` yet unless IPv6 is already fully working

On the local host:

- reserve a static LAN IP or DHCP reservation
- disable UPnP
- allow inbound `443/tcp` and `8883/tcp`
- do not expose `8000`, `18083`, or `8086`

## 2. Public Environment File

Start from the public template:

```bash
cp .env.public.example .env
```

Then replace the placeholder values in `.env`, especially:

- `DATA_HUB_PUBLIC_API_URL`
- `DATA_HUB_MQTT_HOST`
- `DATA_HUB_ADMIN_TOKEN`
- `DATA_HUB_MQTT_PASSWORD`
- `DATA_HUB_EMQX_API_PASSWORD`
- `DATA_HUB_INFLUX_TOKEN`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`
- all remaining placeholder passwords

Keep these public deployment defaults:

- `DATA_HUB_MQTT_HOST=mqtt.<domain>`
- `DATA_HUB_MQTT_TLS_CA_CERT=`
- `DATA_HUB_EMQX_TLS_CERTFILE=/opt/emqx/certs/production/server/fullchain.pem`
- `DATA_HUB_EMQX_TLS_KEYFILE=/opt/emqx/certs/production/server/privkey.pem`
- `DATA_HUB_EMQX_TLS_CACERTFILE=/opt/emqx/certs/production/ca/ca.crt`

These values are intentionally no longer repeated in `.env`; Docker Compose derives them from the canonical settings above:

- `EMQX_DASHBOARD__DEFAULT_USERNAME`
- `EMQX_DASHBOARD__DEFAULT_PASSWORD`
- `DOCKER_INFLUXDB_INIT_MODE`
- `DOCKER_INFLUXDB_INIT_USERNAME`
- `DOCKER_INFLUXDB_INIT_PASSWORD`
- `DOCKER_INFLUXDB_INIT_ORG`
- `DOCKER_INFLUXDB_INIT_BUCKET`
- `DOCKER_INFLUXDB_INIT_ADMIN_TOKEN`

## 3. AWS Credentials For Certbot Route 53

The `/opt/certbot-route53/bin/certbot --dns-route53` command needs AWS credentials on the local host.
Use a dedicated IAM user with a minimal Route 53 policy and store the access key in the default shared credentials file.

e.g minimal policy for dedicated IAM user on AWS :
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "route53:ListHostedZones",
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": "route53:GetChange",
      "Resource": "arn:aws:route53:::change/*"
    },
    {
      "Effect": "Allow",
      "Action": "route53:ChangeResourceRecordSets",
      "Resource": "arn:aws:route53:::hostedzone/YOUR_HOSTED_ZONE_ID"
    }
  ]
}
```

Create the credentials file on the host if it does not already exist:

```bash
mkdir -p ~/.aws
chmod 700 ~/.aws
nano ~/.aws/credentials
```

Use standard INI format:

```ini
[default]
aws_access_key_id = REPLACE_WITH_YOUR_ACCESS_KEY_ID
aws_secret_access_key = REPLACE_WITH_YOUR_SECRET_ACCESS_KEY
```

Then lock the file down:

```bash
chmod 600 ~/.aws/credentials
```

Notes:

- do not commit this file or copy it into the repo
- do not paste the secret into shell history or shared notes
- this runbook stores the credentials under the operator user's home directory, for example `/home/sam/.aws/credentials`
- when Certbot is run with `sudo`, pass `AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials` so the root process can still read the operator credential file

## 4. Nginx Public Vhost

Install the repo-provided Nginx snippets:

- [`config/nginx/hub.public-http.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public-http.conf.example)
- [`config/nginx/hub.public.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public.conf.example)

Setup steps:

1. Include `hub.public-http.conf.example` from the top-level `http {}` block in your host nginx config.
2. Copy `hub.public.conf.example` into your enabled sites config.
3. Replace `hub.example.com` with your real public hostname.
4. Test and reload Nginx:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

This vhost only exposes:

- `GET /health`
- `POST /api/v1/enrollment`

Admin endpoints remain private.

## 5. Issue Public Certificates With Certbot

Use the dedicated virtualenv Certbot binary created in Step 1.

Issue the Hub API cert:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  /opt/certbot-route53/bin/certbot certonly --dns-route53 -d hub.example.com
```

Issue the MQTT broker cert:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  /opt/certbot-route53/bin/certbot certonly --dns-route53 -d mqtt.example.com
```

Nginx reads the Hub certificate directly from:

- `/etc/letsencrypt/live/hub.example.com/fullchain.pem`
- `/etc/letsencrypt/live/hub.example.com/privkey.pem`

EMQX does not read directly from the Certbot live path in this repo layout.
The broker cert must be copied into `certs/production/`.

## 6. Install The MQTT Broker Certificate Into The Repo

Use the repo-provided helper:

```bash
sudo /ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.example.com
```

This does all of the following:

- copies `fullchain.pem` into `certs/production/server/fullchain.pem`
- copies `privkey.pem` into `certs/production/server/privkey.pem`
- creates `certs/production/ca/ca.crt` if it does not already exist
- reloads Nginx
- restarts EMQX

## 7. Install A Renewal Hook

Certbot deploy hooks run without arguments, so create a tiny host wrapper that points at the MQTT live directory:

```bash
sudo tee /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh >/dev/null <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.example.com
EOF
sudo chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh
```

Then dry-run renewal:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  /opt/certbot-route53/bin/certbot renew --dry-run
```

## 8. Start The Stack

```bash
docker compose up -d --build
```

## 9. Router And Firewall Exposure

This deployment only needs two public inbound ports on the local machine:

- `443/tcp` for the Hub HTTPS endpoint on Nginx
- `8883/tcp` for the EMQX MQTT TLS listener

If `ufw` is enabled on the host, allow only those two inbound ports:

```bash
sudo ufw allow 443/tcp comment 'data_hub hub https'
sudo ufw allow 8883/tcp comment 'data_hub mqtt tls'
```

Confirm the firewall state:

```bash
sudo ufw status verbose
```

For an IPv4-only rollout, do not publish `AAAA` records and review any IPv6 allow rules before exposing the host publicly.

Then add router port-forwarding rules to the host LAN IP that runs Nginx and Docker Compose.
For a Deco-style router UI, use `Custom` service entries with `TCP` only and keep the internal and external ports the same.

Example values:

- Hub API: service name `data_hub_https`, external port `443`, internal port `443`, internal IP `192.168.68.108`
- MQTT TLS: service name `data_hub_mqtt_tls`, external port `8883`, internal port `8883`, internal IP `192.168.68.108`

Keep these closed from the internet:

- `80/tcp` unless you intentionally add an HTTP redirect or another ACME method later
- `8000/tcp`
- `18083/tcp`
- `8086/tcp`

After the firewall and router rules are in place, validate from an external network before distributing any enrollment tokens.

## 10. External Validation

From an external network:

Verify HTTPS:

```bash
curl -fsS https://hub.example.com/health
```

Verify MQTT TLS hostname and chain:

```bash
openssl s_client -connect mqtt.example.com:8883 -servername mqtt.example.com </dev/null
```

Verify the public API does not expose admin paths:

```bash
curl -i https://hub.example.com/api/v1/sites
curl -i https://hub.example.com/api/v1/events/stream
```

Verify the local-only admin path still works from the host:

```bash
curl http://127.0.0.1:8000/health
```

## 11. First Enrollment Test

1. Create an invite from the host against `127.0.0.1:8000`.
2. On a Home Assistant instance outside your LAN, run managed setup.
3. Use:
   - Hub API URL: `https://hub.example.com`
   - Enrollment token: the issued `enrollment_token`
4. Confirm Home Assistant connects to `mqtt.example.com:8883` without a custom CA file.
5. Confirm telemetry and heartbeat messages appear in `docker compose logs -f data_hub emqx`.
