# Public Self-Hosted Deployment

This guide is for the current `data_hub` architecture when you want to expose it on public DNS names that point to a local machine, such as:

- `hub.example.com`
- `mqtt.example.com`

It is written for the code and Compose layout currently in this repo. It does not assume an AWS-hosted broker or a rewrite of the transport model.

## Verified Current Network Flow

The current managed enrollment flow is:

1. Home Assistant calls `POST /api/v1/enrollment` on the Hub API URL.
2. `data_hub` validates the enrollment token.
3. `data_hub` returns MQTT connection details.
4. Home Assistant connects directly to the MQTT broker.
5. Telemetry, desired config, heartbeats, and commands all flow over MQTT.

That means a public deployment needs two separate reachable surfaces:

- an HTTPS endpoint for the Hub API
- an MQTT over TLS endpoint for the broker

The current Compose file already keeps most services private:

- `data_hub` API is published as `127.0.0.1:8000`
- EMQX admin API is published as `127.0.0.1:18083`
- InfluxDB is published as `127.0.0.1:8086`
- only EMQX MQTT TLS is published broadly on `8883`

## Repo-Provided Public Deployment Files

This repo now includes public deployment helpers for the Route 53 + host Nginx path:

- [`.env.public.example`](/ssd2/Gaian/Workspace/data_hub/.env.public.example)
- [`config/nginx/hub.public-http.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public-http.conf.example)
- [`config/nginx/hub.public.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public.conf.example)
- [`certs/production/README.md`](/ssd2/Gaian/Workspace/data_hub/certs/production/README.md)
- [`scripts/reload_public_tls.sh`](/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh)
- [`docs/host-nginx-certbot-route53.md`](/ssd2/Gaian/Workspace/data_hub/docs/host-nginx-certbot-route53.md)
- [`docs/influxdb-bootstrap.md`](/ssd2/Gaian/Workspace/data_hub/docs/influxdb-bootstrap.md)

## Recommended Default Shape

Recommended default:

- `hub.example.com:443` on a reverse proxy running on the local machine
- reverse proxy forwards to `127.0.0.1:8000`
- `mqtt.example.com:8883` goes directly to EMQX
- EMQX admin API and InfluxDB remain internal-only
- admin API access is not left broadly open on the public internet

Flow:

- Home Assistant -> `https://hub.example.com` -> reverse proxy -> `127.0.0.1:8000` -> `data_hub`
- Home Assistant -> `mqtt.example.com:8883` -> EMQX TLS listener
- `data_hub` -> `http://emqx:18083/api/v5` -> EMQX admin API on the Docker network
- `data_hub` -> `http://influxdb:8086` -> InfluxDB on the Docker network

Why this is the default:

- it matches the current codebase
- it keeps TLS termination for the API out of the FastAPI container
- it keeps EMQX admin and InfluxDB off the public internet
- it keeps the public attack surface limited to `443` and `8883`

## Public Versus Internal-Only

Public:

- `hub.example.com:443`
- `mqtt.example.com:8883`
- optional `hub.example.com:80` only if you later choose to use it for redirect behavior or a different ACME flow

Internal-only:

- `127.0.0.1:8000` for the Hub API backend
- `127.0.0.1:18083` for the EMQX management API
- `127.0.0.1:8086` for InfluxDB
- Docker-only traffic between `data_hub`, EMQX, and InfluxDB
- all secrets and state files under `.env`, `/app/data`, and Docker volumes

Do not make these public:

- `DATA_HUB_EMQX_API_URL`
- EMQX dashboard or management API
- InfluxDB HTTP API
- raw `data_hub` port `8000`

## Route 53 And Host Prep

Create two DNS records in Route 53:

- `hub.example.com` -> your public IPv4 address
- `mqtt.example.com` -> your public IPv4 address

Host prerequisites:

- reserve a static LAN IP or DHCP reservation
- disable UPnP
- patch the OS and Docker
- allow inbound `443/tcp` and `8883/tcp`
- keep `8000`, `18083`, and `8086` off the public internet

If your public IPv4 changes over time, pair Route 53 with a dynamic DNS updater after the initial test phase.

## Environment Variables For Public Deployment

For the public path, start from [`.env.public.example`](/ssd2/Gaian/Workspace/data_hub/.env.public.example) instead of `.env.example`.

Public-facing values returned to Home Assistant:

- `DATA_HUB_PUBLIC_API_URL`
  - set to `https://hub.example.com`
- `DATA_HUB_MQTT_HOST`
  - set to `mqtt.example.com`
- `DATA_HUB_MQTT_PORT`
  - usually `8883`
- `DATA_HUB_MQTT_TRANSPORT`
  - keep `tcp` with the current EMQX config
- `DATA_HUB_MQTT_TOPIC_PREFIX`
  - returned to Home Assistant during enrollment

Internal-only values that matter for the public broker path:

- `DATA_HUB_MQTT_TLS_CA_CERT`
  - leave empty when using a publicly trusted broker certificate
- `DATA_HUB_EMQX_TLS_CACERTFILE`
- `DATA_HUB_EMQX_TLS_CERTFILE`
- `DATA_HUB_EMQX_TLS_KEYFILE`
- `DATA_HUB_EMQX_API_URL`
- all remaining admin, MQTT, and InfluxDB secrets

InfluxDB remains private and internal-only in this deployment shape:

- keep `DATA_HUB_INFLUX_URL` pointed at the Docker-internal service, usually `http://influxdb:8086`
- do not create a public subdomain for InfluxDB
- do not terminate public TLS for InfluxDB
- do not forward `8086/tcp` through the router or host firewall

Some container-only settings are now derived in Docker Compose instead of repeated in `.env`:

- `EMQX_DASHBOARD__DEFAULT_USERNAME` derives from `DATA_HUB_EMQX_API_USERNAME`
- `EMQX_DASHBOARD__DEFAULT_PASSWORD` derives from `DATA_HUB_EMQX_API_PASSWORD`
- `DOCKER_INFLUXDB_INIT_MODE` is fixed to `setup`
- `DOCKER_INFLUXDB_INIT_USERNAME` derives from `DATA_HUB_INFLUX_ADMIN_USERNAME`
- `DOCKER_INFLUXDB_INIT_PASSWORD` derives from `DATA_HUB_INFLUX_ADMIN_PASSWORD`
- `DOCKER_INFLUXDB_INIT_ORG` derives from `DATA_HUB_INFLUX_ORG`
- `DOCKER_INFLUXDB_INIT_BUCKET` derives from `DATA_HUB_INFLUX_BUCKET`
- `DOCKER_INFLUXDB_INIT_ADMIN_TOKEN` derives from `DATA_HUB_INFLUX_TOKEN`

Important:

- `DATA_HUB_MQTT_HOST` is the one canonical broker hostname for both Home Assistant and `data_hub`
- when EMQX presents a public certificate for `mqtt.example.com`, `data_hub` should also connect to `mqtt.example.com`
- otherwise `data_hub` will fail TLS hostname verification against the broker certificate
- the included Compose file gives the EMQX container a Docker network alias matching `DATA_HUB_MQTT_HOST`, so `data_hub` can resolve the same public hostname internally without hairpin NAT

## Certificate Layout

Development certificates stay under `certs/generated/`.

Public MQTT broker certificates now live under `certs/production/`:

- `certs/production/server/fullchain.pem`
- `certs/production/server/privkey.pem`
- `certs/production/ca/ca.crt`

Why this matters:

- the dev certificate generator deletes `certs/generated/`
- public broker certificates should not share that lifecycle
- the Docker Compose stack only bind-mounts `./certs`, so EMQX must read broker certs from inside this repo path unless you change the mount strategy

For one-way TLS with `verify_none`, `ca/ca.crt` may be left empty. If your policy requires a CA bundle there, replace it.

EMQX uses `certfile` for the full certificate chain. If your public certificate is not directly issued by a root CA, use the `fullchain.pem` output from Certbot.

## Reverse Proxy And Renewal

Use host-level Nginx for `hub.example.com`.

The repo provides:

- `config/nginx/hub.public-http.conf.example` for the `http {}` rate-limit zone
- `config/nginx/hub.public.conf.example` for the public vhost

Publicly expose only:

- `GET /health`
- `POST /api/v1/enrollment`

Keep admin operations private through Tailscale, VPN, or SSH tunnel.

Certificate flow:

- Nginx reads the Hub API certificate directly from the host Certbot live path
- EMQX reads the MQTT certificate from `certs/production/`
- use `scripts/reload_public_tls.sh` to copy the current Certbot MQTT cert into `certs/production/`, reload Nginx, and restart EMQX

The exact host workflow is documented in
[`docs/host-nginx-certbot-route53.md`](/ssd2/Gaian/Workspace/data_hub/docs/host-nginx-certbot-route53.md).

## Validation Checklist

From an external network, verify all of the following:

- `https://hub.example.com/health` returns success with a valid public certificate
- `openssl s_client -connect mqtt.example.com:8883 -servername mqtt.example.com` succeeds
- public admin paths are not reachable through Nginx
- raw `8000`, `18083`, and `8086` are not internet-reachable
- Home Assistant managed setup succeeds without a custom CA file
- telemetry and heartbeat traffic appear in `docker compose logs -f data_hub emqx`
- `certbot renew --dry-run` followed by the deploy hook completes cleanly
