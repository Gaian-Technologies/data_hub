from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .protocol import (
    COMMAND_ACK_SCHEMA,
    COMMAND_REQUEST_SCHEMA,
    DESIRED_SCHEMA,
    HEARTBEAT_SCHEMA,
    REPORTED_SCHEMA,
    TELEMETRY_SCHEMA,
)


class TelemetryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_id: str
    state: str
    available: bool = True
    attributes: dict[str, Any] = Field(default_factory=dict)
    last_changed: datetime | None = None
    last_updated: datetime | None = None


class TelemetryBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema: Literal[TELEMETRY_SCHEMA] = TELEMETRY_SCHEMA
    site_id: str
    message_id: str
    sent_at: datetime
    sequence: int
    config_version: int
    interval_seconds: int
    items: list[TelemetryRecord]


class DesiredConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema: Literal[DESIRED_SCHEMA] = DESIRED_SCHEMA
    site_id: str
    config_version: int
    enabled: bool
    telemetry_interval_seconds: int
    heartbeat_interval_seconds: int
    updated_at: datetime

    @field_validator("telemetry_interval_seconds", "heartbeat_interval_seconds")
    @classmethod
    def validate_positive_interval(cls, value: int) -> int:
        if value < 1:
            raise ValueError("interval must be at least 1 second")
        return value


class DesiredConfigPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    telemetry_interval_seconds: int | None = None
    heartbeat_interval_seconds: int | None = None

    @field_validator("telemetry_interval_seconds", "heartbeat_interval_seconds")
    @classmethod
    def validate_optional_positive_interval(cls, value: int | None) -> int | None:
        if value is not None and value < 1:
            raise ValueError("interval must be at least 1 second")
        return value


class ReportedState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema: Literal[REPORTED_SCHEMA] = REPORTED_SCHEMA
    site_id: str
    connected: bool
    selected_entities: list[str]
    command_entities: list[str]
    telemetry_enabled: bool
    telemetry_interval_seconds: int
    heartbeat_interval_seconds: int
    applied_config_version: int
    published_at: datetime


class Heartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema: Literal[HEARTBEAT_SCHEMA] = HEARTBEAT_SCHEMA
    site_id: str
    connected: bool
    telemetry_enabled: bool
    applied_config_version: int
    sequence: int
    sent_at: datetime


class CommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema: Literal[COMMAND_REQUEST_SCHEMA] = COMMAND_REQUEST_SCHEMA
    site_id: str
    command_id: str
    entity_id: str
    service: str
    service_data: dict[str, Any] = Field(default_factory=dict)
    issued_at: datetime

    @field_validator("service")
    @classmethod
    def validate_service_format(cls, value: str) -> str:
        if "." not in value:
            raise ValueError("service must be in the form <domain>.<service>")
        return value


class CommandDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_id: str
    service: str
    service_data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("service")
    @classmethod
    def validate_service_format(cls, value: str) -> str:
        if "." not in value:
            raise ValueError("service must be in the form <domain>.<service>")
        return value


class CommandAck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema: Literal[COMMAND_ACK_SCHEMA] = COMMAND_ACK_SCHEMA
    site_id: str
    command_id: str
    entity_id: str
    service: str
    status: Literal["completed", "failed", "rejected"]
    reason: str | None = None
    sent_at: datetime


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_type: str
    emitted_at: datetime
    payload: dict[str, Any]


class SiteRuntimeState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site_id: str
    last_telemetry_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    last_reported_at: datetime | None = None
    last_command_ack_at: datetime | None = None
    last_sequence: int | None = None
    reported: ReportedState | None = None


class SiteStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site_id: str
    desired: DesiredConfig | None = None
    runtime: SiteRuntimeState | None = None


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    mqtt_connected: bool
    known_sites: int
