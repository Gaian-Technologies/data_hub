from __future__ import annotations

from dataclasses import dataclass
import os


def _get_required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _get_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


@dataclass(slots=True, frozen=True)
class Settings:
    bind_host: str
    bind_port: int
    mqtt_host: str
    mqtt_port: int
    mqtt_topic_prefix: str
    mqtt_client_id: str
    tls_ca_cert: str
    tls_client_cert: str
    tls_client_key: str
    state_file: str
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
            mqtt_host=os.getenv("DATA_HUB_MQTT_HOST", "emqx"),
            mqtt_port=_get_int("DATA_HUB_MQTT_PORT", 8883),
            mqtt_topic_prefix=os.getenv("DATA_HUB_MQTT_TOPIC_PREFIX", "ha_telemetry/v1").strip("/"),
            mqtt_client_id=os.getenv("DATA_HUB_MQTT_CLIENT_ID", "data_hub"),
            tls_ca_cert=_get_required("DATA_HUB_TLS_CA_CERT"),
            tls_client_cert=_get_required("DATA_HUB_TLS_CLIENT_CERT"),
            tls_client_key=_get_required("DATA_HUB_TLS_CLIENT_KEY"),
            state_file=os.getenv("DATA_HUB_STATE_FILE", "/app/data/state.json"),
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
