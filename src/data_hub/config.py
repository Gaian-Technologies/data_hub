from __future__ import annotations

from dataclasses import dataclass
import os
from urllib.parse import urlparse

DEFAULT_PUBLIC_API_URL = "https://hub.example.com"
DEFAULT_PUBLIC_MQTT_HOST = "mqtt.example.com"


def _get_required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _get_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _get_optional(name: str) -> str | None:
    value = os.getenv(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


@dataclass(slots=True, frozen=True)
class Settings:
    bind_host: str
    bind_port: int
    public_api_url: str
    admin_token: str
    mqtt_host: str
    mqtt_port: int
    mqtt_public_host: str
    mqtt_public_port: int
    mqtt_transport: str
    mqtt_topic_prefix: str
    mqtt_client_id: str
    mqtt_username: str
    mqtt_password: str
    mqtt_tls_ca_cert: str | None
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
        mqtt_host = os.getenv("DATA_HUB_MQTT_HOST", "emqx")
        mqtt_port = _get_int("DATA_HUB_MQTT_PORT", 8883)
        return cls(
            bind_host=os.getenv("DATA_HUB_BIND_HOST", "0.0.0.0"),
            bind_port=_get_int("DATA_HUB_BIND_PORT", 8000),
            public_api_url=os.getenv("DATA_HUB_PUBLIC_API_URL", DEFAULT_PUBLIC_API_URL).rstrip("/"),
            admin_token=_get_required("DATA_HUB_ADMIN_TOKEN"),
            mqtt_host=mqtt_host,
            mqtt_port=mqtt_port,
            mqtt_public_host=os.getenv("DATA_HUB_MQTT_PUBLIC_HOST", DEFAULT_PUBLIC_MQTT_HOST).strip(),
            mqtt_public_port=_get_int("DATA_HUB_MQTT_PUBLIC_PORT", mqtt_port),
            mqtt_transport=os.getenv("DATA_HUB_MQTT_TRANSPORT", "tcp"),
            mqtt_topic_prefix=os.getenv("DATA_HUB_MQTT_TOPIC_PREFIX", "ha_telemetry/v1").strip("/"),
            mqtt_client_id=os.getenv("DATA_HUB_MQTT_CLIENT_ID", "data_hub"),
            mqtt_username=os.getenv("DATA_HUB_MQTT_USERNAME", "data_hub"),
            mqtt_password=_get_required("DATA_HUB_MQTT_PASSWORD"),
            mqtt_tls_ca_cert=_get_optional("DATA_HUB_MQTT_TLS_CA_CERT"),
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
            influx_url=os.getenv("DATA_HUB_INFLUX_URL", "http://influxdb:8086"),
            influx_org=os.getenv("DATA_HUB_INFLUX_ORG", "telemetry"),
            influx_bucket=os.getenv("DATA_HUB_INFLUX_BUCKET", "telemetry"),
            influx_token=_get_required("DATA_HUB_INFLUX_TOKEN"),
        )

    def resolve_public_api_url(self, request_base_url: str | None = None) -> str:
        if self.public_api_url != DEFAULT_PUBLIC_API_URL:
            return self.public_api_url
        if request_base_url:
            return request_base_url.rstrip("/")
        return self.public_api_url

    def resolve_public_mqtt_host(self, request_base_url: str | None = None) -> str:
        if self.mqtt_public_host != DEFAULT_PUBLIC_MQTT_HOST:
            return self.mqtt_public_host
        if request_base_url:
            parsed = urlparse(request_base_url)
            if parsed.hostname:
                return parsed.hostname
        return self.mqtt_public_host
