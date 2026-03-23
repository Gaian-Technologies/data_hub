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
- optional `hub.example.com:80` only if you use HTTP-01 ACME validation or an HTTP to HTTPS redirect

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

## Route 53 And DNS

Create two DNS records in Route 53:

- `hub.example.com` -> your public IPv4 address
- `mqtt.example.com` -> your public IPv4 address

If you also publish IPv6:

- only add `AAAA` records if the local machine really has working public IPv6 and the firewall is configured for it
- if IPv6 is not fully configured, do not publish `AAAA` records yet

Practical defaults:

- start with a low TTL while testing
- use a reserved DHCP lease or static LAN address for the target machine
- if your ISP changes your public IP, pair Route 53 with a reliable dynamic DNS updater

## Local Machine Requirements

The local machine needs all of the following:

- Docker and Docker Compose
- a reverse proxy for `hub.example.com`
- a publicly trusted certificate for `hub.example.com`
- a publicly trusted certificate for `mqtt.example.com`
- router port forwarding from the internet to the machine
- host firewall rules that allow only the required inbound ports
- a certificate renewal process
- reliable time sync

Recommended host posture:

- dedicate a machine or VM to this stack if possible
- disable UPnP on the router
- keep the OS patched
- restrict SSH to trusted source IPs or a VPN
- back up `.env` and persistent volumes

## Required Port Forwarding

Forward these ports from your router to the local machine:

- `443/TCP` -> reverse proxy
- `8883/TCP` -> EMQX

Optional:

- `80/TCP` -> reverse proxy only if you use HTTP-01 ACME validation or want a plain HTTP redirect

Do not forward:

- `8000/TCP`
- `18083/TCP`
- `8086/TCP`

## Required Firewall Rules

Allow inbound:

- `443/TCP`
- `8883/TCP`
- optional `80/TCP` if needed for ACME or redirect behavior

Deny inbound:

- everything else by default

Recommended additional controls:

- source-IP allowlist for SSH
- reverse-proxy rate limiting on the enrollment endpoint
- reverse-proxy request size limits
- reverse-proxy access logs and failed-request monitoring

## Environment Variables For Public Deployment

Public-facing values returned to Home Assistant:

- `DATA_HUB_PUBLIC_API_URL`
  - set to `https://hub.example.com`
- `DATA_HUB_MQTT_PUBLIC_HOST`
  - set to `mqtt.example.com`
- `DATA_HUB_MQTT_PUBLIC_PORT`
  - usually `8883`
- `DATA_HUB_MQTT_TRANSPORT`
  - keep `tcp` with the current EMQX config
- `DATA_HUB_MQTT_TOPIC_PREFIX`
  - returned to Home Assistant during enrollment

Internal-only values:

- `DATA_HUB_MQTT_HOST`
- `DATA_HUB_MQTT_PORT`
- `DATA_HUB_MQTT_USERNAME`
- `DATA_HUB_MQTT_PASSWORD`
- `DATA_HUB_MQTT_CLIENT_ID`
- `DATA_HUB_MQTT_TLS_CA_CERT`
- `DATA_HUB_EMQX_API_URL`
- `DATA_HUB_EMQX_API_USERNAME`
- `DATA_HUB_EMQX_API_PASSWORD`
- `DATA_HUB_ADMIN_TOKEN`
- `DATA_HUB_INFLUX_URL`
- `DATA_HUB_INFLUX_ORG`
- `DATA_HUB_INFLUX_BUCKET`
- `DATA_HUB_INFLUX_TOKEN`
- `DOCKER_INFLUXDB_INIT_*`
- `EMQX_DASHBOARD__DEFAULT_*`

Recommended `.env` values for a public deployment:

```dotenv
DATA_HUB_PUBLIC_API_URL=https://hub.example.com

DATA_HUB_MQTT_HOST=mqtt.example.com
DATA_HUB_MQTT_PORT=8883
DATA_HUB_MQTT_PUBLIC_HOST=mqtt.example.com
DATA_HUB_MQTT_PUBLIC_PORT=8883
DATA_HUB_MQTT_TRANSPORT=tcp
DATA_HUB_MQTT_TLS_CA_CERT=

DATA_HUB_EMQX_API_URL=http://emqx:18083/api/v5
```

Important:

- when EMQX presents a public certificate for `mqtt.example.com`, `data_hub` should also connect to `mqtt.example.com`, not `emqx`
- otherwise `data_hub` will fail TLS hostname verification against the broker certificate
- the included Compose file gives the EMQX container a Docker network alias matching `DATA_HUB_MQTT_PUBLIC_HOST`, so `data_hub` can resolve the same public hostname internally without hairpin NAT
- when using a publicly trusted MQTT certificate, leave `DATA_HUB_MQTT_TLS_CA_CERT` unset so the Python client uses the system trust store

## TLS Certificate Setup

Do not use the generated development CA for public testers.

For public deployment:

- use a publicly trusted certificate for `hub.example.com`
- use a publicly trusted certificate for `mqtt.example.com`
- use separate certificates or one SAN certificate covering both names

Route 53 makes DNS-01 ACME validation a good default because:

- it works even if you do not expose port `80`
- it works well when the service is behind a home router
- it avoids temporary HTTP challenge routing changes

Certificate placement:

- install the Hub API certificate on the reverse proxy
- install the MQTT certificate in the EMQX certificate paths mounted from [`certs`](/ssd2/Gaian/Workspace/data_hub/certs)

With the current EMQX config, the broker reads:

- server certificate from `certs/generated/server/server.crt`
- server key from `certs/generated/server/server.key`
- CA file from `certs/generated/ca/ca.crt`

For a public certificate deployment, replace those mounted broker files with your real certificate material in the same paths or adjust the EMQX config to point at your preferred mounted paths.

Operational note:

- after certificate renewal, reload or restart the reverse proxy
- restart or reload EMQX so it picks up the renewed broker certificate

## Reverse Proxy For `hub.example.com`

A reverse proxy is required for the current codebase if you want `https://hub.example.com`.

Why:

- `data_hub` itself serves plain HTTP
- Compose intentionally publishes it only to `127.0.0.1:8000`
- the reverse proxy should be the only internet-facing HTTP service

Recommended public policy:

- expose `POST /api/v1/enrollment`
- expose `GET /health` if you need an external health check
- keep admin endpoints private or IP-restricted

Recommended admin access:

- use an SSH tunnel, VPN, or Tailscale for the admin API
- or allowlist only your fixed office or home IP at the reverse proxy

Example Nginx shape:

```nginx
server {
    listen 443 ssl http2;
    server_name hub.example.com;

    ssl_certificate     /etc/ssl/data_hub/fullchain.pem;
    ssl_certificate_key /etc/ssl/data_hub/privkey.pem;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    location = /health {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location = /api/v1/enrollment {
        limit_except POST { deny all; }
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    location ^~ /api/v1/admin/ { deny all; }
    location = /api/v1/sites { deny all; }
    location ^~ /api/v1/sites/ { deny all; }
    location = /api/v1/events/stream { deny all; }
    location / { return 404; }
}
```

If you want remote admin access without a tunnel, replace `deny all` with source-IP allowlists.

## MQTT Listener Guidance

For the current codebase, do not put a reverse proxy in front of MQTT by default.

Default:

- expose EMQX directly on `8883`
- use TLS on the broker itself
- keep `listeners.ws.default` and `listeners.wss.default` disabled unless you intentionally add WebSocket support

This matches the current Home Assistant integration, which defaults to MQTT over TLS/TCP.

## Security Notes

Use these defaults:

- strong random values for `DATA_HUB_ADMIN_TOKEN`, MQTT passwords, EMQX dashboard password, and InfluxDB credentials
- no public EMQX dashboard
- no public InfluxDB HTTP API
- no public raw `data_hub` port
- public certs for public hostnames
- admin API restricted behind VPN, SSH tunnel, or source-IP allowlists
- monitoring on reverse-proxy logs, EMQX logs, and `data_hub` logs

Current application-level facts worth knowing:

- admin endpoints use bearer-token authentication only
- there is no built-in rate limiting in the FastAPI app
- MQTT WebSocket transport is not enabled in the current EMQX config

That is why reverse-proxy controls matter for public exposure.

## Viable Deployment Shapes

### Shape A: Recommended

- `hub.example.com` on a reverse proxy
- only enrollment and health exposed publicly
- admin API reachable through tunnel, VPN, or source-IP allowlist
- `mqtt.example.com:8883` direct to EMQX

Pros:

- lowest public attack surface
- fits the current repo well
- avoids extra TCP proxy layers

Cons:

- admin operations require an operator access path

### Shape B: Simpler But Broader

- `hub.example.com` on a reverse proxy
- all Hub API paths exposed publicly
- admin endpoints protected only by bearer token
- `mqtt.example.com:8883` direct to EMQX

Pros:

- easiest operator workflow

Cons:

- wider public HTTP attack surface
- weaker compliance posture

### Shape C: Full Edge Proxying

- reverse proxy handles both HTTPS and TCP/TLS entry points
- EMQX itself stays private behind the proxy

Pros:

- single edge layer

Cons:

- more moving parts
- not necessary for the current repo

## Recommended Deployment Checklist

1. Point `hub.example.com` and `mqtt.example.com` at the same public IP in Route 53.
2. Forward `443/TCP` and `8883/TCP` from the router to the host.
3. Keep `8000`, `18083`, and `8086` unforwarded and host-local only.
4. Install a public certificate for `hub.example.com` on the reverse proxy.
5. Install a public certificate for `mqtt.example.com` on EMQX.
6. Set `DATA_HUB_PUBLIC_API_URL=https://hub.example.com`.
7. Set `DATA_HUB_MQTT_PUBLIC_HOST=mqtt.example.com`.
8. Set `DATA_HUB_MQTT_HOST=mqtt.example.com`.
9. Leave `DATA_HUB_EMQX_API_URL` internal as `http://emqx:18083/api/v5`.
10. Leave `DATA_HUB_MQTT_TLS_CA_CERT` empty when using a public MQTT certificate.
11. Restrict or tunnel the admin API instead of leaving it broadly public.
12. Verify from an external network that `https://hub.example.com/health` and `mqtt.example.com:8883` are reachable.

## What Does Not Need To Change

You do not need to change the core enrollment design for this public test setup.

The current architecture is workable as long as:

- the API and MQTT broker are both reachable
- the API uses HTTPS
- the broker uses a certificate that matches the hostname returned to Home Assistant
- internal-only services stay internal-only
