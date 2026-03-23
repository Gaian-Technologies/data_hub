# data_hub

data_hub is the receiving side of the system. It runs:

- EMQX as the Message Queuing Telemetry Transport (MQTT) broker
- InfluxDB as the telemetry database
- a Python FastAPI service for enrollment, policy, ingest, and command dispatch

## What Home Assistant Needs

Home Assistant managed setup needs two things from data_hub:

- a Hub API URL
- an enrollment token

The Hub API URL is the base URL of the data_hub HTTP API that Home Assistant can reach.
Examples:

- `http://100.118.146.18:8000`
- `http://192.168.1.50:8000`
- `https://hub.example.com`

The enrollment token is created by the admin invite endpoint.

## Local Or Tailscale Quick Start

1. Copy the example environment file.

    cp .env.example .env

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

    {"status":"ok","mqtt_connected":true,"known_sites":0}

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

The enrollment response tells Home Assistant which broker host and API URL to use.
These come from:

- `DATA_HUB_PUBLIC_API_URL`
- `DATA_HUB_MQTT_PUBLIC_HOST`
- `DATA_HUB_MQTT_PUBLIC_PORT`

For local or Tailscale development, if those values are still the placeholders from `.env.example`, data_hub falls back to the host used in the incoming Hub API URL.
That makes local testing simpler, but for a real deployment you should still set the public values explicitly.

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

- Port `8000` must be reachable from Home Assistant.
- Port `8883` must be reachable from Home Assistant.
- The broker certificate must match the host or IP that Home Assistant uses.
- If Home Assistant reports `Timed out waiting for the hub to respond` and no enrollment request appears in `data_hub` logs, the problem is network reachability from Home Assistant to the Hub API URL.
- For public production use, replace the example values in `.env` and use a publicly trusted TLS certificate.
