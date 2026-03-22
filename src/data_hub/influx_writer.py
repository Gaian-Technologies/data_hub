from __future__ import annotations

import asyncio
import json

from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS

from .config import Settings
from .models import TelemetryBatch


def _coerce_numeric(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class InfluxWriter:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: InfluxDBClient | None = None
        self._write_api = None

    async def start(self) -> None:
        await asyncio.to_thread(self._start_sync)

    async def stop(self) -> None:
        await asyncio.to_thread(self._stop_sync)

    async def write_telemetry(self, batch: TelemetryBatch) -> None:
        await asyncio.to_thread(self._write_telemetry_sync, batch)

    def _start_sync(self) -> None:
        self._client = InfluxDBClient(
            url=self._settings.influx_url,
            token=self._settings.influx_token,
            org=self._settings.influx_org,
        )
        self._write_api = self._client.write_api(write_options=SYNCHRONOUS)

    def _stop_sync(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._write_api = None

    def _write_telemetry_sync(self, batch: TelemetryBatch) -> None:
        if self._write_api is None:
            raise RuntimeError("Influx writer has not been started")

        points: list[Point] = []
        for item in batch.items:
            point = (
                Point("ha_entity_state")
                .tag("site_id", batch.site_id)
                .tag("entity_id", item.entity_id)
                .tag("domain", item.entity_id.split(".", 1)[0])
                .field("state_text", item.state)
                .field("available", item.available)
                .field("attributes_json", json.dumps(item.attributes, sort_keys=True))
                .field("config_version", batch.config_version)
                .field("interval_seconds", batch.interval_seconds)
            )

            numeric_value = _coerce_numeric(item.state)
            if numeric_value is not None:
                point.field("state_numeric", numeric_value)

            for field_name in ("friendly_name", "unit_of_measurement", "device_class", "state_class"):
                field_value = item.attributes.get(field_name)
                if isinstance(field_value, (str, int, float, bool)):
                    point.field(field_name, field_value)

            timestamp = item.last_updated or item.last_changed or batch.sent_at
            point.time(timestamp, WritePrecision.NS)
            points.append(point)

        if points:
            self._write_api.write(
                bucket=self._settings.influx_bucket,
                org=self._settings.influx_org,
                record=points,
            )
