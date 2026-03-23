# data_hub

data_hub is the central receiving side of the system. It runs:

- EMQX as the MQTT 5 broker
- InfluxDB as the telemetry store
- a Python FastAPI service that manages invites, enrolls sites, provisions MQTT credentials in EMQX, ingests telemetry, writes to InfluxDB, publishes desired telemetry policy, and sends remote commands

The broker, ingest path, and storage path are kept separate so the system stays maintainable as it grows.

## Architecture

MQTT topics:

- <topic_prefix>/sites/<site_id>/telemetry
- <topic_prefix>/sites/<site_id>/desired
- <topic_prefix>/sites/<site_id>/reported
- <topic_prefix>/sites/<site_id>/heartbeat
- <topic_prefix>/sites/<site_id>/commands/request
- <topic_prefix>/sites/<site_id>/commands/ack

Default topic prefix: ha_telemetry/v1

Security model:

- MQTT over Transport Layer Security (TLS) only
- server-authenticated TLS on the broker
- unique per-site MQTT username and password credentials
- EMQX built-in password authentication
- EMQX access control list (ACL) rules limit each site to its own topic namespace
- data_hub has its own service account and can access every site namespace
- managed enrollment happens over HTTPS through the hub API
- remote commands are off by default unless the site is allowed to receive commands and desired config enables them

Persistence model:

- SQLite stores site registrations and invite metadata
- a JSON state file stores retained desired policy and lightweight runtime state
- InfluxDB stores telemetry time series

## Quick Start

1. Copy the environment file.

    cp .env.example .env

2. Edit .env.

Set strong values for at least these variables:

- DATA_HUB_ADMIN_TOKEN
- DATA_HUB_MQTT_PASSWORD
- DATA_HUB_EMQX_API_PASSWORD
- DATA_HUB_INFLUX_TOKEN
- DOCKER_INFLUXDB_INIT_PASSWORD
- DOCKER_INFLUXDB_INIT_ADMIN_TOKEN
- EMQX_DASHBOARD__DEFAULT_PASSWORD

3. Set the public endpoints used by Home Assistant clients.

Important values:

- DATA_HUB_PUBLIC_API_URL
- DATA_HUB_MQTT_PUBLIC_HOST
- DATA_HUB_MQTT_PUBLIC_PORT

4. For local development or self-hosted testing, generate development certificates before starting Docker Compose. This step is required because the example environment file points the broker and API client at those generated TLS files.

    python3 scripts/generate_dev_certs.py mqtt.example.com

This creates a certificate authority (CA) and a server certificate for EMQX. The certificate always includes subject alternative names (SANs) for localhost, emqx, and 127.0.0.1.

5. Start the stack.

    docker compose up -d --build

6. Verify the API.

    curl http://127.0.0.1:8000/health

## Managed Enrollment

Issue an invite with the admin token:

    curl -X POST http://127.0.0.1:8000/api/v1/admin/invites \
      -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{
        "note": "first site",
        "max_uses": 1,
        "commands_allowed": false
      }'

The response includes an invite_code. A Home Assistant user enters:

- the hub URL
- the invite code
- the entities to publish

The integration exchanges the invite for:

- site_id
- MQTT broker host and port
- topic prefix
- site-scoped MQTT credentials

For managed or community use, the broker should present a publicly trusted TLS certificate so Home Assistant users do not need a custom CA file.

## Admin API

All admin endpoints require:

- Authorization: Bearer <DATA_HUB_ADMIN_TOKEN>

Important endpoints:

- POST /api/v1/admin/invites
- GET /api/v1/sites
- PUT /api/v1/sites/{site_id}/desired
- POST /api/v1/sites/{site_id}/commands
- POST /api/v1/sites/{site_id}/credentials/rotate
- DELETE /api/v1/sites/{site_id}
- GET /api/v1/events/stream

Public enrollment endpoint:

- POST /api/v1/enrollment

## Desired Config And Commands

Desired config controls:

- whether telemetry is enabled
- whether commands are enabled for the site
- telemetry interval
- heartbeat interval

A command is accepted only when all of the following are true:

- the site was enrolled with commands_allowed = true
- the desired config for the site has commands_enabled = true
- the Home Assistant integration has that entity in both the telemetry list and command-enabled list
- the requested service is in the integration allow-list

## InfluxDB Storage Model

Telemetry is written to the measurement named ha_entity_state.

Tags:

- site_id
- entity_id
- domain

Fields:

- state_text
- state_numeric when the entity state parses as a number
- available
- attributes_json
- friendly_name
- unit_of_measurement
- device_class
- state_class
- config_version
- interval_seconds

## Operational Notes

- Keep port 8883 open publicly only when needed.
- Keep 18083, 8086, and 8000 local-only unless they are behind a proper reverse proxy and authentication layer.
- Managed Home Assistant onboarding assumes a publicly trusted TLS certificate on the hub.
- For local development with a private CA, use the integration advanced setup path and provide the CA file manually.
- The current site registry uses SQLite. If the service grows substantially, that registry can move to Postgres without changing the Home Assistant setup experience.

## Files Of Interest

- docker-compose.yml: local deployment
- config/emqx/base.hocon: broker TLS and password-auth setup
- config/emqx/acl.conf: topic authorization
- src/data_hub/runtime.py: invite, enrollment, rotation, revoke, and policy orchestration
- src/data_hub/mqtt_service.py: broker-facing ingest and control path
- src/data_hub/site_registry.py: site and invite persistence
- src/data_hub/api.py: enrollment and admin API
