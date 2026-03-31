"""InfluxDB write path for historical Home Assistant telemetry."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging

from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.exceptions import InfluxDBError
from influxdb_client.client.write_api import SYNCHRONOUS
from influxdb_client.rest import ApiException

from .config import Settings
from .models import TelemetryBatch

LOGGER = logging.getLogger(__name__)


def _coerce_numeric(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

class InfluxWriter:
    """Validate Influx bootstrap state and persist telemetry batches."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: InfluxDBClient | None = None
        self._write_api = None
        self._ready = False
        self._last_error: str | None = None

    async def start(self) -> None:
        await asyncio.to_thread(self._start_sync)

    async def stop(self) -> None:
        await asyncio.to_thread(self._stop_sync)

    async def write_telemetry(self, batch: TelemetryBatch) -> None:
        await asyncio.to_thread(self._write_telemetry_sync, batch)

    async def purge_site(self, site_id: str) -> None:
        await asyncio.to_thread(self._purge_site_sync, site_id)

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def _start_sync(self) -> None:
        self._client = InfluxDBClient(
            url=self._settings.influx_url,
            token=self._settings.influx_token,
            org=self._settings.influx_org,
        )
        self._write_api = self._client.write_api(write_options=SYNCHRONOUS)
        self._validate_bootstrap_sync()
        self._ready = True
        self._last_error = None

    def _stop_sync(self) -> None:
        self._ready = False
        if self._client is not None:
            self._client.close()
            self._client = None
            self._write_api = None

    def _write_telemetry_sync(self, batch: TelemetryBatch) -> None:
        if self._write_api is None:
            raise RuntimeError("Influx writer has not been started")

        points: list[Point] = []
        for item in batch.items:
            # One measurement stores the latest entity snapshot fields so the
            # bucket stays queryable without a second relational schema layer.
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

            for field_name in (
                "friendly_name",
                "unit_of_measurement",
                "device_class",
                "state_class",
                "gaian_signal_role",
                "gaian_power_sign_convention",
            ):
                field_value = item.attributes.get(field_name)
                if isinstance(field_value, (str, int, float, bool)):
                    point.field(field_name, field_value)

            timestamp = item.last_updated or item.last_changed or batch.sent_at
            point.time(timestamp, WritePrecision.NS)
            points.append(point)

        if points:
            try:
                self._write_api.write(
                    bucket=self._settings.influx_bucket,
                    org=self._settings.influx_org,
                    record=points,
                )
                self._ready = True
                self._last_error = None
            except ApiException as err:
                self._ready = False
                self._last_error = self._format_api_error(err)
                LOGGER.error(
                    "InfluxDB telemetry write failed for bucket=%s org=%s url=%s: %s",
                    self._settings.influx_bucket,
                    self._settings.influx_org,
                    self._settings.influx_url,
                    self._last_error,
                )
                raise RuntimeError(self._last_error) from err
            except InfluxDBError as err:
                self._ready = False
                self._last_error = f"InfluxDB write failed: {err}"
                LOGGER.error(self._last_error)
                raise RuntimeError(self._last_error) from err

    def _purge_site_sync(self, site_id: str) -> None:
        if self._client is None:
            raise RuntimeError("Influx writer has not been started")

        predicate_site_id = site_id.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))
        try:
            # Delete uses an Influx predicate expression, so the site identifier
            # must be escaped before it is interpolated into the filter.
            self._client.delete_api().delete(
                start=datetime(1970, 1, 1, tzinfo=timezone.utc),
                stop=datetime.now(timezone.utc) + timedelta(days=1),
                predicate=f'_measurement="ha_entity_state" AND site_id="{predicate_site_id}"',
                bucket=self._settings.influx_bucket,
                org=self._settings.influx_org,
            )
            self._ready = True
            self._last_error = None
        except ApiException as err:
            self._ready = False
            self._last_error = self._format_api_error(err)
            LOGGER.error(
                "InfluxDB site purge failed for site_id=%s bucket=%s org=%s url=%s: %s",
                site_id,
                self._settings.influx_bucket,
                self._settings.influx_org,
                self._settings.influx_url,
                self._last_error,
            )
            raise RuntimeError(self._last_error) from err
        except InfluxDBError as err:
            self._ready = False
            self._last_error = f"InfluxDB site purge failed: {err}"
            LOGGER.error(self._last_error)
            raise RuntimeError(self._last_error) from err

    def _validate_bootstrap_sync(self) -> None:
        if self._client is None:
            raise RuntimeError("Influx writer has not been started")

        try:
            bucket = self._client.buckets_api().find_bucket_by_name(self._settings.influx_bucket)
        except ApiException as err:
            self._ready = False
            self._last_error = self._format_api_error(err)
            raise RuntimeError(
                "InfluxDB bootstrap validation failed. "
                f"Check DATA_HUB_INFLUX_URL, DATA_HUB_INFLUX_ORG, DATA_HUB_INFLUX_BUCKET, "
                f"DATA_HUB_INFLUX_TOKEN, and re-bootstrap the InfluxDB volume if needed. "
                f"Details: {self._last_error}"
            ) from err
        except InfluxDBError as err:
            self._ready = False
            self._last_error = f"InfluxDB bootstrap validation failed: {err}"
            raise RuntimeError(self._last_error) from err

        if bucket is None:
            self._ready = False
            self._last_error = (
                "InfluxDB bootstrap validation failed: "
                f"bucket '{self._settings.influx_bucket}' does not exist. "
                "This usually means the InfluxDB volume was initialized with different "
                "DATA_HUB_INFLUX_ORG / DATA_HUB_INFLUX_BUCKET / DATA_HUB_INFLUX_TOKEN values. "
                "For an early-stage reset, remove only the InfluxDB volume and start the stack again."
            )
            raise RuntimeError(self._last_error)

    def _format_api_error(self, err: ApiException) -> str:
        details = f"HTTP {err.status}"
        body = getattr(err, "body", None)
        if body:
            details = f"{details}: {body}"
        if err.status == 401:
            return (
                "InfluxDB rejected the configured token during bootstrap or write. "
                "Check DATA_HUB_INFLUX_TOKEN and ensure the InfluxDB volume was initialized "
                "with the same token. For an early-stage reset, remove only the InfluxDB volume "
                "and start the stack again. "
                f"Details: {details}"
            )
        return f"InfluxDB API request failed: {details}"
