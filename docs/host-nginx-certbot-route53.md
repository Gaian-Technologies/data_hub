# Host Nginx + Certbot + Route 53 Runbook

This runbook is the reproducible host-side path for the supported secondary
local self-hosted deployment.
It assumes a fresh Ubuntu host that will run the supported public stack
locally.

Use it alongside [`docs/public-self-hosted-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/public-self-hosted-deployment.md).
For the primary production target on AWS, use [`docs/aws-ec2-primary-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/aws-ec2-primary-deployment.md).

## Why This Host Architecture Exists

The supported system exposes two different public protocols:

- HTTPS for Home Assistant enrollment against the Hub API
- MQTT over TLS for ongoing telemetry traffic

This leads to a clean split of responsibility on the host:

- Nginx publishes `https://example.com`, serves the static website, and proxies only the public portal and Hub API paths to `127.0.0.1`
- Certbot obtains and renews the public certificates
- the Route 53 DNS plugin lets Certbot complete ACME DNS-01 validation without opening port `80`
- Route 53 provides the public DNS records that point at the local machine
- EMQX terminates MQTT TLS directly on `mqtt.example.com:8883`

This shape keeps the public surfaces minimal, and leaves the EMQX admin API and InfluxDB private.

## 1. Install Host Packages

```bash
sudo apt update
sudo apt install -y nginx python3 python3-venv
```

Do not rely on a distro `certbot` package as the baseline for this deployment.
Use a dedicated virtual environment instead.

```bash
sudo mkdir -p /opt/certbot-route53
sudo chown "$USER":"$USER" /opt/certbot-route53
python3 -m venv /opt/certbot-route53
/opt/certbot-route53/bin/pip install --upgrade pip
/opt/certbot-route53/bin/pip install certbot certbot-dns-route53
```

Verify the dedicated binary:

```bash
/opt/certbot-route53/bin/certbot --version
```

## 2. Prepare DNS And The Repo Environment File

In Route 53, create two `A` records that point to the same public IPv4:

- `example.com`
- `mqtt.example.com`

Use a low TTL such as `300` during the initial test phase.
Do not publish `AAAA` records yet unless IPv6 is fully configured.

In the repo, create `.env` from the canonical template:

```bash
cp .env.example .env
```

Fill at least these values before starting the stack:

- `DATA_HUB_PUBLIC_API_URL=https://example.com`
- `DATA_HUB_MQTT_HOST=mqtt.example.com`
- `DATA_HUB_ADMIN_TOKEN`
- `DATA_HUB_SITE_CREDENTIAL_SECRET`
- `DATA_HUB_MQTT_PASSWORD`
- `DATA_HUB_EMQX_API_PASSWORD`
- `DATA_HUB_EMQX_NODE_COOKIE`
- `DATA_HUB_INFLUX_TOKEN`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`

Keep `DATA_HUB_SITE_CREDENTIAL_SECRET` stable once real sites are enrolled. Changing it invalidates existing site MQTT passwords.

EMQX reads the broker certificate from the repo-mounted `certs/` directory.

For the supported public host shape, also clone:

- [`/ssd2/Gaian/Workspace/enrollment_portal`](/ssd2/Gaian/Workspace/enrollment_portal) to `/srv/enrollment_portal`
- [`/ssd2/Gaian/Workspace/telemetry_website`](/ssd2/Gaian/Workspace/telemetry_website) to `/srv/telemetry_website`

The host Nginx vhost serves static website files from `/srv/telemetry_website/src`
and proxies the portal on `127.0.0.1:8100`.

## 3. Create AWS Credentials For Certbot Route 53

Create a dedicated IAM user with a minimal Route 53 policy scoped to your hosted zone.
A working minimal policy is:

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

Store the access key on the host in the shared AWS credentials file.
Use a dedicated named profile so this does not interfere with other AWS work on
the same machine:

```bash
mkdir -p ~/.aws
chmod 700 ~/.aws
nano ~/.aws/credentials
```

Use standard INI format:

```ini
[certbot-route53]
aws_access_key_id = REPLACE_WITH_YOUR_ACCESS_KEY_ID
aws_secret_access_key = REPLACE_WITH_YOUR_SECRET_ACCESS_KEY
```

Lock the file down:

```bash
chmod 600 ~/.aws/credentials
```

The supported invocation pattern is to run Certbot with `sudo` while explicitly
pointing it at the operator credential file and profile:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  AWS_PROFILE=certbot-route53 \
  /opt/certbot-route53/bin/certbot certonly --dns-route53 -d example.com --dry-run
```

## 4. Issue The Real Certificates

Issue the Hub API certificate:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  AWS_PROFILE=certbot-route53 \
  /opt/certbot-route53/bin/certbot certonly --dns-route53 -d example.com
```

Issue the MQTT broker certificate:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  AWS_PROFILE=certbot-route53 \
  /opt/certbot-route53/bin/certbot certonly --dns-route53 -d mqtt.example.com
```

The apex-domain certificate will live under:

- `/etc/letsencrypt/live/example.com/fullchain.pem`
- `/etc/letsencrypt/live/example.com/privkey.pem`

The MQTT certificate will live under:

- `/etc/letsencrypt/live/mqtt.example.com/fullchain.pem`
- `/etc/letsencrypt/live/mqtt.example.com/privkey.pem`

## 5. Install The Nginx Hub Vhost

This repo provides two Nginx templates:

- [`config/nginx/hub.public-http.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public-http.conf.example)
- [`config/nginx/hub.public.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public.conf.example)

Install them on the host, replace `example.com` with your real apex domain,
point the TLS files at `/etc/letsencrypt/live/example.com/`, and keep the
website root on `/srv/telemetry_website/src`.

Then validate and reload:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

The supported public vhost exposes:

- `GET /`
- `GET /quicksetup`
- `GET /health`
- `POST /api/v1/enrollment`
- `GET/POST /enroll`
- `GET/POST /enroll/verify`
- `GET /enroll/static/*`

The validated public portal flow uses:

- one Cloudflare Turnstile widget on `example.com`
- Amazon SES for verification-code email delivery

Keep admin operations private.

The supported Nginx edge limits are:

- `/api/v1/enrollment`: `10r/m`
- `/enroll`: `20r/m`
- `/enroll/verify`: `30r/m`

These edge limits complement the stricter application-level rate limits inside
`enrollment_portal`.

## 6. Install The MQTT Certificate Into The Repo

EMQX reads the broker certificate from the repo-mounted `certs/` directory, not directly from the Certbot live path.
Use the helper script:

```bash
sudo /ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.example.com
```

That copies the broker certificate into the repo, reloads Nginx, and restarts EMQX.

## 7. Install A Renewal Hook

Create a deploy hook so broker certificate rotation stays automatic:

```bash
sudo tee /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh >/dev/null <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.example.com
EOF
sudo chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh
```

Dry-run renewal:

```bash
sudo AWS_SHARED_CREDENTIALS_FILE=/home/<user>/.aws/credentials \
  AWS_PROFILE=certbot-route53 \
  /opt/certbot-route53/bin/certbot renew --dry-run
```

## 8. Start The Stack

```bash
cd /srv/data_hub
docker compose up -d --build
```

Start the portal:

```bash
cd /srv/enrollment_portal
docker compose up -d --build
```

Local health check:

```bash
curl -sS http://127.0.0.1:8000/health
curl -sS http://127.0.0.1:8100/health
```

## 9. Firewall And Router Exposure

Allow only the two required inbound ports on the host:

```bash
sudo ufw allow 443/tcp comment 'data_hub hub https'
sudo ufw allow 8883/tcp comment 'data_hub mqtt tls'
sudo ufw status verbose
```

On the router, forward:

- external `443/tcp` -> `<host-lan-ip>:443`
- external `8883/tcp` -> `<host-lan-ip>:8883`

Do not forward `8000`, `18083`, or `8086`.

## 10. Validate Externally

From an external network, confirm:

```bash
curl -fsS https://example.com/health
openssl s_client -connect mqtt.example.com:8883 -servername mqtt.example.com </dev/null
```

Then complete one real Home Assistant managed enrollment with:

- Hub API URL: `https://example.com`
- Enrollment token issued from the local admin invite API
