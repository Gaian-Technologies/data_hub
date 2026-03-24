"""Environment-backed configuration for the supported public deployment shape."""

from __future__ import annotations

from dataclasses import dataclass
import os


def _get_required(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise ValueError(f"Missing required environment variable: {name}")
    return value.strip()


def _get_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


@dataclass(slots=True, frozen=True)
class Settings:
    """Canonical runtime settings loaded from `DATA_HUB_*` environment variables."""

    bind_host: str
    bind_port: int
    public_api_url: str
    admin_token: str
    site_credential_secret: str
    mqtt_host: str
    mqtt_port: int
    mqtt_topic_prefix: str
    mqtt_client_id: str
    mqtt_username: str
    mqtt_password: str
    emqx_api_url: str
    emqx_api_username: str
    emqx_api_password: str
    state_file: str
    registry_db_file: str
    default_telemetry_interval_seconds: int
    default_heartbeat_interval_seconds: int
    influx_url: str
    influx_org: str
    influx_bucket: str
    influx_token: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            bind_host=os.getenv("DATA_HUB_BIND_HOST", "0.0.0.0"),
            bind_port=_get_int("DATA_HUB_BIND_PORT", 8000),
            public_api_url=_get_required("DATA_HUB_PUBLIC_API_URL").rstrip("/"),
            admin_token=_get_required("DATA_HUB_ADMIN_TOKEN"),
            site_credential_secret=_get_required("DATA_HUB_SITE_CREDENTIAL_SECRET"),
            mqtt_host=_get_required("DATA_HUB_MQTT_HOST"),
            mqtt_port=_get_int("DATA_HUB_MQTT_PORT", 8883),
            mqtt_topic_prefix=os.getenv("DATA_HUB_MQTT_TOPIC_PREFIX", "ha_telemetry/v1").strip("/"),
            mqtt_client_id=os.getenv("DATA_HUB_MQTT_CLIENT_ID", "data_hub").strip(),
            mqtt_username=_get_required("DATA_HUB_MQTT_USERNAME"),
            mqtt_password=_get_required("DATA_HUB_MQTT_PASSWORD"),
            emqx_api_url=os.getenv("DATA_HUB_EMQX_API_URL", "http://emqx:18083/api/v5").rstrip("/"),
            emqx_api_username=_get_required("DATA_HUB_EMQX_API_USERNAME"),
            emqx_api_password=_get_required("DATA_HUB_EMQX_API_PASSWORD"),
            state_file=os.getenv("DATA_HUB_STATE_FILE", "/app/data/state.json"),
            registry_db_file=os.getenv("DATA_HUB_REGISTRY_DB_FILE", "/app/data/site_registry.sqlite3"),
            default_telemetry_interval_seconds=_get_int(
                "DATA_HUB_SITE_DEFAULT_TELEMETRY_INTERVAL_SECONDS",
                30,
            ),
            default_heartbeat_interval_seconds=_get_int(
                "DATA_HUB_SITE_DEFAULT_HEARTBEAT_INTERVAL_SECONDS",
                60,
            ),
            influx_url=os.getenv("DATA_HUB_INFLUX_URL", "http://influxdb:8086").rstrip("/"),
            influx_org=_get_required("DATA_HUB_INFLUX_ORG"),
            influx_bucket=_get_required("DATA_HUB_INFLUX_BUCKET"),
            influx_token=_get_required("DATA_HUB_INFLUX_TOKEN"),
        )

    def resolve_public_api_url(self) -> str:
        return self.public_api_url

    def resolve_public_mqtt_host(self) -> str:
        return self.mqtt_host
