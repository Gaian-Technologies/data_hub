# Public Self-Hosted Deployment

This guide documents the supported secondary deployment target for `data_hub` when you want to expose the stack from a local machine on public DNS.
Use it for development, lab use, or non-production self-hosting.

For the primary production target, use [`docs/aws-ec2-primary-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/aws-ec2-primary-deployment.md).

Example public names:

- `hub.example.com`
- `mqtt.example.com`

## Verified Network Flow

The working managed-enrollment flow is:

1. Home Assistant calls `POST /api/v1/enrollment` on `https://hub.example.com`.
2. `data_hub` validates the `enrollment_token`.
3. `data_hub` returns MQTT connection details.
4. Home Assistant connects directly to `mqtt.example.com:8883` over TLS.
5. Telemetry, desired config, and heartbeats all flow over MQTT.
6. `data_hub` consumes telemetry from MQTT and writes it to InfluxDB.

That means the supported design needs two public surfaces:

- the Hub API on HTTPS
- the MQTT broker on MQTT over TLS

## Recommended Default Shape

Use this as the default deployment:

- `hub.example.com:443` -> host Nginx -> `127.0.0.1:8000`
- `mqtt.example.com:8883` -> EMQX directly
- `127.0.0.1:18083` -> EMQX admin API, private only
- `127.0.0.1:8086` -> InfluxDB, private only

Why this shape is the default:

- it keeps the FastAPI backend and admin services off the public internet
- it avoids transport rewrites or HTTP tunneling tricks
- it keeps the public attack surface limited to `443` and `8883`

## Public Versus Internal-Only

Public:

- `https://hub.example.com`
- `mqtt.example.com:8883`

Internal-only:

- `127.0.0.1:8000`
- `127.0.0.1:18083` 
- `127.0.0.1:8086`
- `DATA_HUB_EMQX_API_URL`
- all MQTT admin credentials, InfluxDB credentials, and admin bearer tokens

Do not expose the EMQX dashboard, EMQX management API, InfluxDB HTTP API, or raw FastAPI port.

## DNS And Host Requirements

Create two Route 53 `A` records:

- `hub.example.com` -> your public IPv4
- `mqtt.example.com` -> your public IPv4

Host prerequisites:

- reserve a static LAN IP or DHCP reservation
- disable UPnP on the router
- patch the OS and Docker runtime
- allow inbound `443/tcp` and `8883/tcp`
- keep `8000`, `18083`, and `8086` closed to the public internet

For the first rollout, keep it IPv4-only unless IPv6 is already configured end to end.

## Canonical Environment File

Start from [`.env.example`](/ssd2/Gaian/Workspace/data_hub/.env.example):

```bash
cp .env.example .env
```

Important public values:

- `DATA_HUB_PUBLIC_API_URL=https://hub.example.com`
- `DATA_HUB_MQTT_HOST=mqtt.example.com`
- `DATA_HUB_MQTT_PORT=8883`
- `DATA_HUB_MQTT_TOPIC_PREFIX=ha_telemetry/v1`

Important internal values:

- `DATA_HUB_SITE_CREDENTIAL_SECRET`
- `DATA_HUB_EMQX_API_URL=http://emqx:18083/api/v5`
- `DATA_HUB_EMQX_API_USERNAME`
- `DATA_HUB_EMQX_API_PASSWORD`
- `DATA_HUB_EMQX_NODE_COOKIE`
- `DATA_HUB_INFLUX_URL=http://influxdb:8086`
- `DATA_HUB_INFLUX_ORG`
- `DATA_HUB_INFLUX_BUCKET`
- `DATA_HUB_INFLUX_TOKEN`
- `DATA_HUB_INFLUX_ADMIN_USERNAME`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`

Important behavior:

- `DATA_HUB_MQTT_HOST` is the single canonical broker hostname for both Home Assistant and `data_hub`
- the Compose stack gives EMQX a Docker network alias matching `DATA_HUB_MQTT_HOST`
- this lets `data_hub` connect to `mqtt.example.com` internally and still validate the public broker certificate cleanly

InfluxDB remains private and internal-only in this deployment shape. It does not need public DNS, public TLS, router forwarding, or reverse proxying.

Keep `DATA_HUB_SITE_CREDENTIAL_SECRET` stable after sites are enrolled. It is the internal secret used to derive recoverable site MQTT passwords.

## Certificates

The supported certificate layout is:

- Hub API certificate: host Certbot live path, read directly by Nginx
- MQTT broker certificate: [`certs/README.md`](/ssd2/Gaian/Workspace/data_hub/certs/README.md), read by EMQX

For the broker certificate inside the repo:

- `certs/fullchain.pem`
- `certs/privkey.pem`

Use [`scripts/reload_public_tls.sh`](/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh) to copy the broker certificate from the host Certbot live path into this layout and restart EMQX.

## Reverse Proxy And Firewall

Use host-level Nginx to publish `https://hub.example.com`.

Expose only:

- `GET /health`
- `POST /api/v1/enrollment`

If you also run the self-service enrollment portal on the same host, expose:

- `GET/POST /request-access`
- `GET/POST /verify`
- `GET /static/*`

The validated portal flow uses one Cloudflare Turnstile widget on
`hub.<domain>`, then email verification codes through Amazon SES.
For the exact portal setup and validated browser flow, use
[`/ssd2/Gaian/Workspace/enrollment_portal/README.md`](/ssd2/Gaian/Workspace/enrollment_portal/README.md).

Keep both layers of request control:

- Nginx edge rate limits on `/api/v1/enrollment`, `/request-access`, and `/verify`
- application-level rate limits inside `enrollment_portal` per IP and per email

Keep admin operations private over VPN or SSH tunnel.

Host firewall:

- allow `443/tcp`
- allow `8883/tcp`
- default deny inbound

Router forwarding:

- external `443/tcp` -> local host `443/tcp`
- external `8883/tcp` -> local host `8883/tcp`

Do not forward `8000`, `18083`, or `8086`.

## Validation Checklist

From an external network, verify all of the following:

- `https://hub.example.com/health` returns success with a valid public certificate
- `openssl s_client -connect mqtt.example.com:8883 -servername mqtt.example.com` succeeds
- Home Assistant managed enrollment succeeds without a custom CA file
- telemetry arrives in `data_hub` and persists in InfluxDB
- public admin paths are not reachable through Nginx
- raw `8000`, `18083`, and `8086` are not internet-reachable
