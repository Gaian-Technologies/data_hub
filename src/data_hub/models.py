from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .protocol import (
    DESIRED_SCHEMA,
    HEARTBEAT_SCHEMA,
    REPORTED_SCHEMA,
    TELEMETRY_SCHEMA,
)

STRICT_MODEL_CONFIG = ConfigDict(extra="forbid")
PROTOCOL_MODEL_CONFIG = ConfigDict(extra="forbid", populate_by_name=True)
SITE_METADATA_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _schema_field(schema_name: str):
    return Field(default=schema_name, alias="schema", serialization_alias="schema")


def _normalize_site_metadata(metadata: dict[str, Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for raw_key, raw_value in metadata.items():
        key = str(raw_key).strip().lower()
        if not key or not SITE_METADATA_KEY_PATTERN.fullmatch(key):
            raise ValueError("site_metadata keys must be lower_snake_case")

        value = str(raw_value).strip()
        if not value:
            continue
        if len(value) > 256:
            raise ValueError("site_metadata values must be 256 characters or fewer")
        normalized[key] = value
    return normalized


class TelemetryRecord(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    entity_id: str
    state: str
    available: bool = True
    attributes: dict[str, Any] = Field(default_factory=dict)
    last_changed: datetime | None = None
    last_updated: datetime | None = None


class TelemetryBatch(BaseModel):
    model_config = PROTOCOL_MODEL_CONFIG

    message_schema: Literal[TELEMETRY_SCHEMA] = _schema_field(TELEMETRY_SCHEMA)
    site_id: str
    message_id: str
    sent_at: datetime
    sequence: int
    config_version: int
    interval_seconds: int
    items: list[TelemetryRecord]


class DesiredConfig(BaseModel):
    model_config = PROTOCOL_MODEL_CONFIG

    message_schema: Literal[DESIRED_SCHEMA] = _schema_field(DESIRED_SCHEMA)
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
    model_config = STRICT_MODEL_CONFIG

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
    model_config = PROTOCOL_MODEL_CONFIG

    message_schema: Literal[REPORTED_SCHEMA] = _schema_field(REPORTED_SCHEMA)
    site_id: str
    connected: bool
    selected_entities: list[str]
    telemetry_enabled: bool
    telemetry_interval_seconds: int
    heartbeat_interval_seconds: int
    applied_config_version: int
    published_at: datetime


class Heartbeat(BaseModel):
    model_config = PROTOCOL_MODEL_CONFIG

    message_schema: Literal[HEARTBEAT_SCHEMA] = _schema_field(HEARTBEAT_SCHEMA)
    site_id: str
    connected: bool
    telemetry_enabled: bool
    applied_config_version: int
    sequence: int
    sent_at: datetime


class EventEnvelope(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    event_type: str
    emitted_at: datetime
    payload: dict[str, Any]


class SiteRegistration(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    site_id: str
    mqtt_username: str
    credential_version: int = 1
    site_metadata: dict[str, str] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    revoked_at: datetime | None = None
    invite_id: str | None = None

    @field_validator("site_metadata")
    @classmethod
    def validate_site_metadata(cls, value: dict[str, Any]) -> dict[str, str]:
        return _normalize_site_metadata(value)


class InviteRecord(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    invite_id: str
    note: str = ""
    site_metadata: dict[str, str] = Field(default_factory=dict)
    max_uses: int | None = None
    used_count: int = 0
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None

    @field_validator("site_metadata")
    @classmethod
    def validate_site_metadata(cls, value: dict[str, Any]) -> dict[str, str]:
        return _normalize_site_metadata(value)


class InviteCreateRequest(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    note: str = ""
    site_metadata: dict[str, str] = Field(default_factory=dict)
    max_uses: int | None = 1
    expires_in_hours: int | None = 168

    @field_validator("max_uses", "expires_in_hours")
    @classmethod
    def validate_optional_positive_int(cls, value: int | None) -> int | None:
        if value is not None and value < 1:
            raise ValueError("value must be at least 1")
        return value

    @field_validator("site_metadata")
    @classmethod
    def validate_site_metadata(cls, value: dict[str, Any]) -> dict[str, str]:
        return _normalize_site_metadata(value)


class InviteIssueResponse(InviteRecord):
    enrollment_token: str


class EnrollmentRequest(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    enrollment_token: str
    site_id: str | None = None


class EnrollmentResponse(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    site_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_transport: Literal["tcp"] = "tcp"
    mqtt_topic_prefix: str
    mqtt_username: str
    mqtt_password: str
    hub_url: str


class SiteCredentialRotationResponse(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    site_id: str
    mqtt_username: str
    mqtt_password: str
    rotated_at: datetime


class SitePurgeResponse(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    site_id: str
    mqtt_username: str
    purged_at: datetime


class SiteRuntimeState(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    site_id: str
    last_telemetry_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    last_reported_at: datetime | None = None
    last_sequence: int | None = None
    reported: ReportedState | None = None


class SiteStatus(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    site_id: str
    registration: SiteRegistration | None = None
    desired: DesiredConfig | None = None
    runtime: SiteRuntimeState | None = None


class HealthResponse(BaseModel):
    model_config = STRICT_MODEL_CONFIG

    status: Literal["ok"]
    mqtt_connected: bool
    influx_ready: bool
    known_sites: int
