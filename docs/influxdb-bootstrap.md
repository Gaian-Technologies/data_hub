# InfluxDB Bootstrap

This runbook documents the supported InfluxDB path for `data_hub`.
It assumes the supported single-host Docker Compose deployment used elsewhere in this repo.

## Why InfluxDB Is In The Stack

InfluxDB is the time-series database for historical telemetry.
Use it as the system-of-record for telemetry retention and querying.

EMQX is still the MQTT broker and auth/control plane.
Do not treat EMQX as the primary long-term telemetry database for this architecture.

## Deployment Shape

The default stack already includes `influxdb:2.7` in `docker-compose.yml` with a persistent Docker volume.
Keep it internal-only:

- `data_hub` connects to `http://influxdb:8086` on the Docker network
- the host only publishes InfluxDB on `127.0.0.1:8086`
- do not expose `8086` through Nginx, router port forwarding, or public firewall rules

On AWS EC2, this same persistence stays inside the instance EBS-backed Docker volumes.
Snapshots of that EBS storage are the backup boundary for the first cloud deployment target.

## Supported Environment Variables

Canonical app settings:

- `DATA_HUB_INFLUX_URL`
- `DATA_HUB_INFLUX_ORG`
- `DATA_HUB_INFLUX_BUCKET`
- `DATA_HUB_INFLUX_TOKEN`

Bootstrap-only operator settings:

- `DATA_HUB_INFLUX_ADMIN_USERNAME`
- `DATA_HUB_INFLUX_ADMIN_PASSWORD`

Docker Compose derives the container init variables from those settings.
Do not edit `DOCKER_INFLUXDB_INIT_*` directly in `.env`.

## First Startup Behavior

On the first startup of an empty InfluxDB volume, the Docker image bootstraps:

- the admin user
- the org
- the bucket
- the admin token

Important:

- this happens only when the InfluxDB volume is empty
- changing token, org, or bucket values later does not reconfigure an existing volume
- if the volume was initialized with the wrong values, `data_hub` will now fail fast during startup with a clear Influx bootstrap error

## Bootstrap Procedure

1. Set these values in `.env`:

```dotenv
DATA_HUB_INFLUX_URL=http://influxdb:8086
DATA_HUB_INFLUX_ORG=telemetry
DATA_HUB_INFLUX_BUCKET=telemetry
DATA_HUB_INFLUX_TOKEN=<strong token>
DATA_HUB_INFLUX_ADMIN_USERNAME=admin
DATA_HUB_INFLUX_ADMIN_PASSWORD=<strong password>
```

2. Start the stack:

```bash
docker compose up -d --build
```

3. Verify health:

```bash
curl -fsS http://127.0.0.1:8000/health
```

Expected shape:

```json
{"status":"ok","mqtt_connected":true,"influx_ready":true,"known_sites":0}
```

## How To Verify Org, Bucket, And Token Alignment

A healthy startup means `data_hub` successfully authenticated to InfluxDB and found the configured bucket.
If you see an Influx bootstrap or `401 unauthorized` error, the most likely cause is that the InfluxDB volume was initialized with different values than the active `.env`.

The high-signal checks are:

- `docker compose logs data_hub` should not show Influx bootstrap or `401 unauthorized` errors
- `/health` should report `influx_ready: true`
- telemetry messages should no longer fail in `data_hub` logs once Home Assistant is publishing

## Early-Stage Clean Reset

For this project stage, the supported recovery path is to reset only InfluxDB when bootstrap values drift.
Do not wipe EMQX or site registry state unless you actually want a full platform reset.

Procedure:

1. Stop the stack:

```bash
docker compose down
```

2. Remove only the InfluxDB volume:

```bash
docker volume rm data_hub_influxdb-data
```

3. Start the stack again:

```bash
docker compose up -d --build
```

4. Verify `/health` and logs again.

## Notes

- Installing `influxdb_client` on the host is not part of the supported deployment path. The dependency is already installed inside the `data_hub` container image.
- If you later move InfluxDB to a separate machine, keep the same logical split: EMQX for transport, InfluxDB for historical telemetry storage.
