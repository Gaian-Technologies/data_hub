# data_hub

data_hub is the receiving side of the system. It runs:

- EMQX as the Message Queuing Telemetry Transport (MQTT) broker
- InfluxDB as the telemetry database
- a Python FastAPI service for enrollment, policy, ingest, and command dispatch

## How The Current Design Works

The current design uses two separate network services:

1. the data_hub HTTP API
2. the MQTT broker

Home Assistant does not send telemetry through the HTTP API.
The flow is:

1. Home Assistant calls the Hub API URL.
2. data_hub validates the enrollment token.
3. data_hub returns MQTT broker connection details.
4. Home Assistant connects directly to the MQTT broker.
5. Telemetry, desired config, and commands all flow over MQTT.

This means the current code does not use one public URL as a relay or tunnel.
The API and MQTT broker must both be reachable from the Home Assistant instance.

For a hardened public self-hosted deployment on public subdomains, see
[`docs/public-self-hosted-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/public-self-hosted-deployment.md).
For the exact host-level Nginx + Certbot + Route 53 workflow, use
[`docs/host-nginx-certbot-route53.md`](/ssd2/Gaian/Workspace/data_hub/docs/host-nginx-certbot-route53.md).
For the InfluxDB bootstrap and reset workflow, use
[`docs/influxdb-bootstrap.md`](/ssd2/Gaian/Workspace/data_hub/docs/influxdb-bootstrap.md).

## What Home Assistant Needs

Home Assistant managed setup needs two inputs from the operator:

- a Hub API URL
- an enrollment token

The Hub API URL is the base URL of the data_hub HTTP API that Home Assistant can reach.
Examples:

- `http://100.118.146.18:8000`
- `http://192.168.1.50:8000`
- `https://hub.example.com`

The enrollment token is created by the admin invite endpoint.

## Important Environment Variables

### Public values returned to Home Assistant

These values are given back to Home Assistant during enrollment and must describe endpoints Home Assistant can actually reach.

- `DATA_HUB_PUBLIC_API_URL`
  - Public HTTP API URL for data_hub
  - Example: `https://hub.example.com`
- `DATA_HUB_MQTT_HOST`
  - Public MQTT broker hostname returned to Home Assistant
  - Example: `mqtt.example.com`
- `DATA_HUB_MQTT_PORT`
  - Public MQTT broker port returned to Home Assistant
  - Example: `8883`

### Internal-only values

These are only used inside the data_hub deployment and should not be exposed publicly.

- `DATA_HUB_EMQX_API_URL`
  - Internal EMQX management API URL used by data_hub to create and rotate MQTT users
  - In Docker Compose this is usually `http://emqx:18083/api/v5`
  - This is not the public broker URL and should not be a public subdomain
- `DATA_HUB_EMQX_TLS_CACERTFILE`
  - EMQX listener CA file path inside the container
  - Use `certs/generated` for dev and `certs/production` for the public deployment path
- `DATA_HUB_EMQX_TLS_CERTFILE`
  - EMQX listener certificate-chain path inside the container
- `DATA_HUB_EMQX_TLS_KEYFILE`
  - EMQX listener private-key path inside the container
- `DATA_HUB_INFLUX_URL`
  - Internal InfluxDB URL used by `data_hub`
  - In Docker Compose this is usually `http://influxdb:8086`
  - This stays internal-only and is not a public endpoint
- `DATA_HUB_INFLUX_ORG`
  - InfluxDB organization name used for telemetry writes
- `DATA_HUB_INFLUX_BUCKET`
  - InfluxDB bucket used as the time-series destination for telemetry
- `DATA_HUB_INFLUX_TOKEN`
  - InfluxDB API token used by `data_hub` to write telemetry
- `DATA_HUB_INFLUX_ADMIN_USERNAME`
  - InfluxDB bootstrap admin username for first container startup
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`
  - InfluxDB bootstrap admin password for first container startup

## What Must Be Reachable

For the current architecture to work remotely:

- Home Assistant must be able to reach the Hub API URL
- Home Assistant must be able to reach the MQTT broker hostname and port returned by enrollment

If both services are on the same machine, that is fine.
You can still use two subdomains that point to the same public IP.

Example:

- `hub.example.com -> your machine public IP`
- `mqtt.example.com -> your machine public IP`

But the services still remain separate:

- `hub.example.com` for the HTTP API
- `mqtt.example.com:8883` for MQTT over TLS

## Local Or Tailscale Quick Start

InfluxDB is part of the default Docker Compose stack. You do not need to install `influxdb_client` on the host.
That Python dependency is already installed in the `data_hub` container image via `pyproject.toml`.


1. Copy the example environment file.

    For local or Tailscale development, use:

        cp .env.example .env

    For the public Route 53 + Nginx deployment path, start from:

        cp .env.public.example .env

2. Generate development certificates before starting Docker Compose.

If Home Assistant will connect to the broker by Tailscale IP, include that IP in the certificate subject alternative names.
Example:

    python3 scripts/generate_dev_certs.py 100.118.146.18

You can also include extra names:

    python3 scripts/generate_dev_certs.py mqtt.example.com 100.118.146.18 my-tailnet-host

If you regenerate certificates later, restart the full stack so EMQX and data_hub both reload them.

3. Start the stack.

    docker compose up -d --build

4. Verify the API.

    curl http://127.0.0.1:8000/health

Expected response:

    {"status":"ok","mqtt_connected":true,"influx_ready":true,"known_sites":0}

## InfluxDB Is Part Of The Default Stack

InfluxDB is the system-of-record for historical telemetry in the current architecture.
EMQX is the MQTT broker, not the long-term telemetry database.

The Compose stack already includes an internal-only `influxdb:2.7` service with a persistent Docker volume.
On the first startup of an empty volume, the InfluxDB image bootstraps the initial org, bucket, and admin token from `.env`.

Supported Influx bootstrap variables:

- `DATA_HUB_INFLUX_URL`
- `DATA_HUB_INFLUX_ORG`
- `DATA_HUB_INFLUX_BUCKET`
- `DATA_HUB_INFLUX_TOKEN`
- `DATA_HUB_INFLUX_ADMIN_USERNAME`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`

Important behavior:

- changing those values later does not reconfigure an already-initialized InfluxDB volume
- if the volume was initialized with the wrong token, org, or bucket, `data_hub` will now fail fast at startup with a clear bootstrap error
- for an early-stage clean reset, remove only the InfluxDB volume and start the stack again

Use [`docs/influxdb-bootstrap.md`](/ssd2/Gaian/Workspace/data_hub/docs/influxdb-bootstrap.md) for the exact bootstrap, verification, and reset steps.

## Why known_sites May Be Greater Than 0

`known_sites` counts persisted enrolled sites, not just currently connected Home Assistant instances.
Docker volumes keep that state across restarts.

That means this is normal:

- `docker compose down` keeps the site registry and Influx data
- `docker compose up` starts again with the previous enrolled sites still present

For a completely clean local reset, remove the volumes too:

    docker compose down -v

## Create An Enrollment Token

Use the admin token from `.env`.
With the example file, that value is:

- `replace-with-a-strong-admin-token`

Create a token:

    curl -X POST http://127.0.0.1:8000/api/v1/admin/invites \
      -H "Authorization: Bearer replace-with-a-strong-admin-token" \
      -H "Content-Type: application/json" \
      -d '{
        "note": "first site",
        "max_uses": 1,
        "commands_allowed": false
      }'

The response includes `enrollment_token`.
That is the exact value to paste into Home Assistant.

## Does The Enrollment Token Expire?

Yes, by default the enrollment token expires after 7 days.
That expiry only affects whether the token can still be used to enroll or re-enroll a site.
It does not limit an already enrolled Home Assistant instance.

After enrollment, Home Assistant uses the issued MQTT credentials, not the enrollment token.
So this does not mean telemetry stops after 7 days.

## Managed Home Assistant Setup

In the Home Assistant integration, use:

- Hub API URL: the real reachable data_hub API URL
- Enrollment token: the `enrollment_token` returned by the invite API

Examples:

- Hub API URL: `http://100.118.146.18:8000`
- Enrollment token: `F9A51E-C3BE1A-81A40F-D58A13`

### Important For Local Or Tailscale Development

Managed setup validates the MQTT broker connection immediately after enrollment.
For local development with the generated private certificate authority (CA), do both of these:

1. Copy `certs/generated/ca/ca.crt` into your Home Assistant config directory.
2. Enter that path in the optional custom CA certificate field in the managed setup form.

If you skip that step, Home Assistant will reject the broker certificate.

## Public Settings Returned To Home Assistant

For local or Tailscale development, if these values are still the placeholders from `.env.example`, data_hub falls back to the host used in the incoming Hub API URL.
That makes local testing simpler, but for a real deployment you should set them explicitly.

## Live Dev Insight

Follow container logs live:

    docker compose logs -f data_hub emqx

Watch the live event stream from data_hub:

    curl -N http://127.0.0.1:8000/api/v1/events/stream \
      -H "Authorization: Bearer replace-with-a-strong-admin-token"

List enrolled sites:

    curl http://127.0.0.1:8000/api/v1/sites \
      -H "Authorization: Bearer replace-with-a-strong-admin-token"

## Useful Endpoints

Admin endpoints:

- `POST /api/v1/admin/invites`
- `GET /api/v1/sites`
- `PUT /api/v1/sites/{site_id}/desired`
- `POST /api/v1/sites/{site_id}/commands`
- `POST /api/v1/sites/{site_id}/credentials/rotate`
- `DELETE /api/v1/sites/{site_id}`
- `GET /api/v1/events/stream`

Public endpoint:

- `POST /api/v1/enrollment`

## Notes

- The configured Hub API URL must be reachable from Home Assistant.
- The configured MQTT broker host and port returned by enrollment must be reachable from Home Assistant.
- The broker certificate must match the host or IP that Home Assistant uses.
- If Home Assistant reports `Timed out waiting for the hub to respond` and no enrollment request appears in `data_hub` logs, the problem is network reachability from Home Assistant to the Hub API URL.
- For public production use, replace the example values in `.env`, use publicly trusted TLS certificates, and follow [`docs/public-self-hosted-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/public-self-hosted-deployment.md).
- For the exact host-level Nginx + Certbot + Route 53 rollout, use [`docs/host-nginx-certbot-route53.md`](/ssd2/Gaian/Workspace/data_hub/docs/host-nginx-certbot-route53.md).
