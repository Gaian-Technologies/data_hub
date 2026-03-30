# data_hub

`data_hub` is the server-side hub for the open-source Home Assistant telemetry
stack in this workspace. It is the service Home Assistant enrolls against and
the service that brokers telemetry into MQTT and InfluxDB.

It runs three services as one stack:

- a FastAPI service for enrollment, policy, and site administration
- EMQX as the public MQTT broker
- InfluxDB as the private time-series database for telemetry history

If you are discovering the stack from this repo first, the other main pieces
are:

- [`ha_telemetry`](/ssd2/Gaian/Workspace/ha_telemetry): the generic Home Assistant custom integration
- [`enrollment_portal`](/ssd2/Gaian/Workspace/enrollment_portal): the optional public email-verification and token-distribution service
- [`telemetry_website`](/ssd2/Gaian/Workspace/telemetry_website): the generic public landing page and quick-setup site

## Supported Architecture

The supported workflow is the production workflow validated in this repo:

1. Home Assistant calls `POST /api/v1/enrollment` on the public Hub API URL.
2. `data_hub` validates the `enrollment_token`.
3. `data_hub` returns MQTT broker connection details.
4. Home Assistant connects directly to the public MQTT broker over TLS.
5. Telemetry, desired config, and heartbeats flow over MQTT.
6. `data_hub` consumes telemetry from MQTT and writes it to InfluxDB.

This means the supported system has two public network surfaces and one internal data store:

- `https://example.com` for the website, quick setup page, enrollment portal, enrollment API, and health
- `mqtt.example.com:8883` for MQTT over TLS
- InfluxDB kept private and internal-only

## Supported Deployment Targets

The repo now supports two deployment targets for the same application architecture:

- primary production target: one hardened AWS EC2 host
- secondary target: local self-hosted deployment for development, lab use, or non-production self-hosting

Both targets keep the same runtime shape:

- host-level Nginx publishes `https://example.com`
- EMQX publishes `mqtt.example.com:8883` directly
- `data_hub` API stays on `127.0.0.1:8000`
- `enrollment_portal` stays on `127.0.0.1:8100`
- EMQX admin stays on `127.0.0.1:18083`
- InfluxDB stays on `127.0.0.1:8086`

Use these runbooks:

- primary AWS target: [`docs/aws-ec2-primary-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/aws-ec2-primary-deployment.md)
- secondary local target: [`docs/public-self-hosted-deployment.md`](/ssd2/Gaian/Workspace/data_hub/docs/public-self-hosted-deployment.md)
- local host TLS path: [`docs/host-nginx-certbot-route53.md`](/ssd2/Gaian/Workspace/data_hub/docs/host-nginx-certbot-route53.md)
- InfluxDB bootstrap: [`docs/influxdb-bootstrap.md`](/ssd2/Gaian/Workspace/data_hub/docs/influxdb-bootstrap.md)
- self-service token distribution design: [`docs/self-service-enrollment.md`](/ssd2/Gaian/Workspace/data_hub/docs/self-service-enrollment.md)
- self-service portal implementation: [`/ssd2/Gaian/Workspace/enrollment_portal/README.md`](/ssd2/Gaian/Workspace/enrollment_portal/README.md)
- generic public website implementation: [`/ssd2/Gaian/Workspace/telemetry_website/README.md`](/ssd2/Gaian/Workspace/telemetry_website/README.md)

## Canonical Environment File

Use [`.env.example`](/ssd2/Gaian/Workspace/data_hub/.env.example) as the only supported template:

```bash
cp .env.example .env
```

The most important operator-facing values are:

- `DATA_HUB_PUBLIC_API_URL`
- `DATA_HUB_MQTT_HOST`
- `DATA_HUB_MQTT_PORT`
- `DATA_HUB_ADMIN_TOKEN`
- `DATA_HUB_SITE_CREDENTIAL_SECRET`
- `DATA_HUB_MQTT_PASSWORD`
- `DATA_HUB_EMQX_API_PASSWORD`
- `DATA_HUB_EMQX_NODE_COOKIE`
- `DATA_HUB_INFLUX_TOKEN`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`

Public values returned to Home Assistant:

- `DATA_HUB_PUBLIC_API_URL`
- `DATA_HUB_MQTT_HOST`
- `DATA_HUB_MQTT_PORT`
- `DATA_HUB_MQTT_TOPIC_PREFIX`

Internal-only values that must not be publicly exposed:

- `DATA_HUB_EMQX_API_URL`
- EMQX dashboard credentials
- InfluxDB URL, token, and bootstrap credentials
- the Hub admin bearer token
- `DATA_HUB_SITE_CREDENTIAL_SECRET` used to derive all site MQTT passwords
- all files under `/app/data` and the Docker volumes

## Start The Stack

After `.env` is filled and the MQTT broker certificate files are in `certs/`, start the stack:

```bash
docker compose up -d --build
```

Check health locally:

```bash
curl -sS http://127.0.0.1:8000/health
```

Expected shape:

```json
{"status":"ok","mqtt_connected":true,"influx_ready":true,"known_sites":0}
```

`known_sites` is the count of persisted enrolled sites, not only currently connected sites.

Follow logs for everything (emqx, datahub, influxdb):
```bash
cd data_hub
docker compose logs -f 
```
or for something specific (e.g emqx MQTT broker):
```bash
docker compose logs -f emqx
```

## Shutdown And Retention

For a normal clean shutdown:

```bash
docker compose stop
```

To stop and remove the containers while keeping all persisted data:

```bash
docker compose down
```

To start the stack again:

```bash
docker compose up -d
```

What is retained across `stop` and `down`:

- InfluxDB telemetry history in the `influxdb-data` Docker volume
- enrolled sites, invite records, and desired config in the `data-hub-data` Docker volume
- EMQX broker data in the `emqx-data` Docker volume
- your `.env`, EMQX config, and broker TLS certificate files on the host

What is not retained:

- live MQTT connections at the moment of shutdown
- in-memory runtime state such as the latest heartbeat/report snapshot until sites reconnect and publish again

Important risk boundary:

- `docker compose down` is safe for normal maintenance and does not delete volumes
- `docker compose down -v` is destructive and removes the persisted Docker volumes, including telemetry history and site registry state
- after the stack starts again, enrolled Home Assistant sites automatically reconnect to MQTT using their persisted credentials
- an abrupt host shutdown can interrupt in-flight telemetry traffic, but there is no special shutdown sequence beyond stopping the Compose stack cleanly

## Create An Enrollment Token

Admin invite issuance stays private. Run it against the local backend using the admin bearer token from `.env`:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/admin/invites \
  -H "Authorization: Bearer <DATA_HUB_ADMIN_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "note": "first site",
    "max_uses": 1,
    "expires_in_hours": 168
  }'
```

The response includes `enrollment_token`. That is the value Home Assistant uses during managed setup.

For the recommended self-service token distribution design, see [`docs/self-service-enrollment.md`](/ssd2/Gaian/Workspace/data_hub/docs/self-service-enrollment.md).
For the validated Turnstile + email-code portal setup, see [`/ssd2/Gaian/Workspace/enrollment_portal/README.md`](/ssd2/Gaian/Workspace/enrollment_portal/README.md).

Invite request fields:

- `note`: free-form operator label for your own tracking. It is not used by Home Assistant.
- `site_metadata`: optional site-scoped attributes stored once in the Hub registry and copied onto the enrolled site record. Use this for portal-collected metadata such as `country`, `site_reference_scheme`, and `site_reference_value`.
- `max_uses`: maximum number of successful enrollments this token allows. Default: `1`. Set `null` for no use limit.
- `expires_in_hours`: how long the token stays valid from the moment it is created. Default: `168` hours (7 days). Set `null` for no expiry.

Important behavior:

- `max_uses` and `expires_in_hours` are enforced by `data_hub` when Home Assistant calls the enrollment endpoint.

Invite response fields:

- `enrollment_token`: the token Home Assistant enters during setup
- `invite_id`: operator-facing record ID for the invite
- `created_at`: when the invite was created
- `expires_at`: when the invite becomes invalid
- `used_count`: number of successful enrollments so far

## What Home Assistant Uses

Home Assistant needs only:

- Hub API URL: `https://example.com`
- Enrollment token: the `enrollment_token` returned by the invite API

The hub returns the MQTT host, port, topic prefix, username, and password automatically.

Keep `DATA_HUB_SITE_CREDENTIAL_SECRET` stable once sites are enrolled. Changing it invalidates every site MQTT password and requires site reauthentication.

## Site Lifecycle

Use these two admin operations intentionally:

- `DELETE /api/v1/sites/{site_id}` revokes a site. The registry record stays, the site is disabled, and the MQTT user is removed. Use this when you want an operational off switch without deleting history.
- `DELETE /api/v1/sites/{site_id}/purge` permanently removes a site from the registry, local desired/runtime state, EMQX auth, and InfluxDB telemetry history. Use this when a site was enrolled by mistake, replaced, or must be fully removed.

Example purge request:

```bash
curl -sS -X DELETE http://127.0.0.1:8000/api/v1/sites/<site_id>/purge \
  -H "Authorization: Bearer <DATA_HUB_ADMIN_TOKEN>"
```

## InfluxDB Role

InfluxDB is the long-term telemetry store in the supported architecture. EMQX is not the historical database.

The Compose stack bootstraps InfluxDB automatically on first startup of an empty volume using these canonical values:

- `DATA_HUB_INFLUX_URL`
- `DATA_HUB_INFLUX_ORG`
- `DATA_HUB_INFLUX_BUCKET`
- `DATA_HUB_INFLUX_TOKEN`
- `DATA_HUB_INFLUX_ADMIN_USERNAME`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`

If those values were wrong when the volume was first created, reset only the InfluxDB volume and bootstrap again. Use [`docs/influxdb-bootstrap.md`](/ssd2/Gaian/Workspace/data_hub/docs/influxdb-bootstrap.md).

## Security Boundaries

Publicly reachable:

- `443/tcp` to Nginx for `example.com`
- `8883/tcp` to EMQX for `mqtt.example.com`

Internal-only:

- `127.0.0.1:8000`
- `127.0.0.1:8100`
- `127.0.0.1:18083`
- `127.0.0.1:8086`
- Docker-only traffic between `data_hub`, EMQX, and InfluxDB

Do not publish the EMQX admin API, InfluxDB, or raw FastAPI backend.

To view the EMQX MQTT Dashboard from the local machine: 
http://127.0.0.1:18083/#/dashboard/overview
