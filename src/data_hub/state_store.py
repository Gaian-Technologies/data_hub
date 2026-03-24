"""Persist desired site config and keep transient runtime observations in memory."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from .config import Settings
from .models import (
    CommandAck,
    DesiredConfig,
    DesiredConfigPatch,
    Heartbeat,
    ReportedState,
    SiteRuntimeState,
    SiteStatus,
    TelemetryBatch,
)
from .protocol import utcnow

class StateStore:
    """Store hub-controlled desired config separately from observed runtime state."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._path = Path(settings.state_file)
        self._lock = asyncio.Lock()
        self._desired_configs: dict[str, DesiredConfig] = {}
        self._runtime_state: dict[str, SiteRuntimeState] = {}

    async def load(self) -> None:
        if not self._path.exists():
            return

        raw = json.loads(self._path.read_text(encoding="utf-8"))
        desired_payloads = raw.get("desired_configs", {})

        async with self._lock:
            self._desired_configs = {
                site_id: DesiredConfig.model_validate(payload)
                for site_id, payload in desired_payloads.items()
            }

    async def list_desired_configs(self) -> list[DesiredConfig]:
        async with self._lock:
            return list(self._desired_configs.values())

    async def ensure_default_desired(
        self,
        site_id: str,
        *,
        commands_enabled: bool = False,
    ) -> DesiredConfig | None:
        async with self._lock:
            if site_id in self._desired_configs:
                return None

            desired = DesiredConfig(
                site_id=site_id,
                config_version=1,
                enabled=True,
                commands_enabled=commands_enabled,
                telemetry_interval_seconds=self._settings.default_telemetry_interval_seconds,
                heartbeat_interval_seconds=self._settings.default_heartbeat_interval_seconds,
                updated_at=utcnow(),
            )
            self._desired_configs[site_id] = desired
            await self._save_locked()
            return desired

    async def update_desired(self, site_id: str, patch: DesiredConfigPatch) -> DesiredConfig:
        async with self._lock:
            current = self._desired_configs.get(site_id)
            if current is None:
                current = DesiredConfig(
                    site_id=site_id,
                    config_version=0,
                    enabled=True,
                    commands_enabled=False,
                    telemetry_interval_seconds=self._settings.default_telemetry_interval_seconds,
                    heartbeat_interval_seconds=self._settings.default_heartbeat_interval_seconds,
                    updated_at=utcnow(),
                )

            update_fields = patch.model_dump(exclude_none=True)
            desired = current.model_copy(
                update={
                    **update_fields,
                    "config_version": current.config_version + 1,
                    "updated_at": utcnow(),
                }
            )
            self._desired_configs[site_id] = desired
            await self._save_locked()
            return desired

    async def disable_site(self, site_id: str) -> DesiredConfig:
        return await self.update_desired(
            site_id,
            DesiredConfigPatch(enabled=False, commands_enabled=False),
        )

    async def purge_site(self, site_id: str) -> None:
        async with self._lock:
            removed_desired = self._desired_configs.pop(site_id, None) is not None
            self._runtime_state.pop(site_id, None)
            if removed_desired:
                await self._save_locked()

    async def get_desired(self, site_id: str) -> DesiredConfig | None:
        async with self._lock:
            return self._desired_configs.get(site_id)

    async def record_reported(self, reported: ReportedState) -> None:
        async with self._lock:
            runtime = self._runtime_state.setdefault(
                reported.site_id,
                SiteRuntimeState(site_id=reported.site_id),
            )
            runtime.last_reported_at = reported.published_at
            runtime.reported = reported

    async def record_heartbeat(self, heartbeat: Heartbeat) -> None:
        async with self._lock:
            runtime = self._runtime_state.setdefault(
                heartbeat.site_id,
                SiteRuntimeState(site_id=heartbeat.site_id),
            )
            runtime.last_heartbeat_at = heartbeat.sent_at
            runtime.last_sequence = heartbeat.sequence

    async def record_telemetry(self, batch: TelemetryBatch) -> None:
        async with self._lock:
            runtime = self._runtime_state.setdefault(
                batch.site_id,
                SiteRuntimeState(site_id=batch.site_id),
            )
            runtime.last_telemetry_at = batch.sent_at
            runtime.last_sequence = batch.sequence

    async def record_command_ack(self, ack: CommandAck) -> None:
        async with self._lock:
            runtime = self._runtime_state.setdefault(
                ack.site_id,
                SiteRuntimeState(site_id=ack.site_id),
            )
            runtime.last_command_ack_at = ack.sent_at

    async def list_site_statuses(self) -> list[SiteStatus]:
        async with self._lock:
            site_ids = sorted(set(self._desired_configs) | set(self._runtime_state))
            return [
                SiteStatus(
                    site_id=site_id,
                    desired=self._desired_configs.get(site_id),
                    runtime=self._runtime_state.get(site_id),
                )
                for site_id in site_ids
            ]

    async def count_sites(self) -> int:
        async with self._lock:
            return len(set(self._desired_configs) | set(self._runtime_state))

    async def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Only desired config is durable. Runtime observations are rebuilt from
        # live MQTT traffic after restart.
        payload = {
            "desired_configs": {
                site_id: config.model_dump(mode="json", by_alias=True)
                for site_id, config in self._desired_configs.items()
            }
        }
        tmp_path = self._path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        tmp_path.replace(self._path)
