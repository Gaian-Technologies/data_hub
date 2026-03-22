# data_hub

`data_hub` is the central receiving side of the system. It runs:

- EMQX as the MQTT 5 broker
- InfluxDB as the telemetry store
- a Python FastAPI service that ingests telemetry, writes to InfluxDB, publishes desired telemetry rates, and sends remote commands

The design is intentionally split into separate services so the broker, ingest path, and storage path can evolve independently.

## Architecture

The MQTT contract is:

- `<topic_prefix>/sites/<site_id>/telemetry`
- `<topic_prefix>/sites/<site_id>/desired`
- `<topic_prefix>/sites/<site_id>/reported`
- `<topic_prefix>/sites/<site_id>/heartbeat`
- `<topic_prefix>/sites/<site_id>/commands/request`
- `<topic_prefix>/sites/<site_id>/commands/ack`

Default `topic_prefix`: `ha_telemetry/v1`

Security model:

- MQTT over TLS only
- mutual TLS between every client and EMQX
- the client certificate CN is used as the MQTT username and client ID
- EMQX ACLs confine each Home Assistant instance to its own `site_id` namespace
- `data_hub` is the only client allowed to access every site namespace
- InfluxDB and the API bind to localhost by default in Compose

## Quick Start

1. Copy the environment file:

```bash
cp .env.example .env
```

2. Edit `.env` and set strong values for:

- `DATA_HUB_INFLUX_TOKEN`
- `INFLUXDB_ADMIN_PASSWORD`
- `INFLUXDB_ADMIN_TOKEN`
- `EMQX_DASHBOARD_PASSWORD`

3. Generate development certificates.

The first argument is the broker DNS name or IP name expected by clients.
The remaining arguments are client certificate CNs. Keep each Home Assistant
certificate CN equal to the `site_id` you will configure in the integration.

```bash
./scripts/generate-dev-certs.sh mqtt.example.com data_hub site_a site_b
```

4. Start the stack:

```bash
docker compose up -d --build
```

5. Verify the HTTP API:

```bash
curl http://127.0.0.1:8000/health
```

6. Watch the live debug stream:

```bash
curl -N http://127.0.0.1:8000/api/v1/events/stream
```

## First Site Configuration

When a new Home Assistant site first connects, `data_hub` auto-creates a retained
desired config using the default intervals from `.env`.

You can override it at any time:

```bash
curl -X PUT http://127.0.0.1:8000/api/v1/sites/site_a/desired \
  -H 'Content-Type: application/json' \
  -d '{
    "enabled": true,
    "telemetry_interval_seconds": 15,
    "heartbeat_interval_seconds": 60
  }'
```

That retained desired config becomes the control signal that the Home Assistant
integration follows.

## Remote Commands

`data_hub` can issue remote commands to command-enabled entities on a site. The
Home Assistant integration only accepts commands for entities explicitly allow-listed
during integration setup.

Example: turn on an `input_boolean`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/sites/site_a/commands \
  -H 'Content-Type: application/json' \
  -d '{
    "entity_id": "input_boolean.remote_test",
    "service": "homeassistant.turn_on",
    "service_data": {}
  }'
```

Command acknowledgements appear on the debug stream and on:

- `<topic_prefix>/sites/<site_id>/commands/ack`

The currently accepted remote services are exposed at:

- `GET /api/v1/protocol`

## InfluxDB Storage Model

Telemetry is written to the `ha_entity_state` measurement.

Tags:

- `site_id`
- `entity_id`
- `domain`

Fields:

- `state_text`
- `state_numeric` when the entity state parses as a number
- `available`
- `attributes_json`
- `friendly_name`
- `unit_of_measurement`
- `device_class`
- `state_class`
- `config_version`
- `interval_seconds`

## Operational Notes

- Keep port `8883` open to the internet only if needed and protect it with host firewall rules.
- Keep `18083`, `8086`, and `8000` local-only unless you deliberately place them behind an authenticated reverse proxy.
- Replace the generated development CA with a proper PKI before production use.
- The ACL file currently assumes the default topic prefix `ha_telemetry/v1`. If you change the prefix, update `config/emqx/acl.conf` to match.
- This stack is production-shaped but still a first pass. For very large fleets, keep EMQX as the MQTT edge and consider adding a downstream event bus behind `data_hub`.

## Files Of Interest

- `docker-compose.yml`: local deployment
- `config/emqx/base.hocon`: TLS listener setup
- `config/emqx/acl.conf`: topic authorization
- `src/data_hub/mqtt_service.py`: broker-facing ingest/control path
- `src/data_hub/influx_writer.py`: InfluxDB writer
- `src/data_hub/api.py`: control API and live debug stream
