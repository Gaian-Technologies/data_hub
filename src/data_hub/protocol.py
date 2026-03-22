from __future__ import annotations

from datetime import UTC, datetime
from typing import Final


PROTOCOL_VERSION: Final[str] = "v1"
DEFAULT_TOPIC_PREFIX: Final[str] = f"ha_telemetry/{PROTOCOL_VERSION}"
TELEMETRY_SCHEMA: Final[str] = "telemetry_batch.v1"
DESIRED_SCHEMA: Final[str] = "desired_config.v1"
REPORTED_SCHEMA: Final[str] = "reported_state.v1"
HEARTBEAT_SCHEMA: Final[str] = "heartbeat.v1"
COMMAND_REQUEST_SCHEMA: Final[str] = "command_request.v1"
COMMAND_ACK_SCHEMA: Final[str] = "command_ack.v1"

ALLOWED_COMMAND_SERVICES: Final[frozenset[str]] = frozenset(
    {
        "button.press",
        "cover.close_cover",
        "cover.open_cover",
        "cover.stop_cover",
        "homeassistant.toggle",
        "homeassistant.turn_off",
        "homeassistant.turn_on",
        "input_boolean.toggle",
        "input_boolean.turn_off",
        "input_boolean.turn_on",
        "input_number.set_value",
        "input_select.select_option",
        "number.set_value",
        "scene.turn_on",
        "select.select_option",
    }
)


def utcnow() -> datetime:
    return datetime.now(tz=UTC)


def normalize_topic_prefix(prefix: str) -> str:
    return prefix.strip("/")


def site_root(prefix: str, site_id: str) -> str:
    return f"{normalize_topic_prefix(prefix)}/sites/{site_id}"


def telemetry_topic(prefix: str, site_id: str) -> str:
    return f"{site_root(prefix, site_id)}/telemetry"


def desired_topic(prefix: str, site_id: str) -> str:
    return f"{site_root(prefix, site_id)}/desired"


def reported_topic(prefix: str, site_id: str) -> str:
    return f"{site_root(prefix, site_id)}/reported"


def heartbeat_topic(prefix: str, site_id: str) -> str:
    return f"{site_root(prefix, site_id)}/heartbeat"


def command_request_topic(prefix: str, site_id: str) -> str:
    return f"{site_root(prefix, site_id)}/commands/request"


def command_ack_topic(prefix: str, site_id: str) -> str:
    return f"{site_root(prefix, site_id)}/commands/ack"


def telemetry_subscription(prefix: str) -> str:
    return f"{normalize_topic_prefix(prefix)}/sites/+/telemetry"


def reported_subscription(prefix: str) -> str:
    return f"{normalize_topic_prefix(prefix)}/sites/+/reported"


def heartbeat_subscription(prefix: str) -> str:
    return f"{normalize_topic_prefix(prefix)}/sites/+/heartbeat"


def command_ack_subscription(prefix: str) -> str:
    return f"{normalize_topic_prefix(prefix)}/sites/+/commands/ack"


def parse_site_channel(prefix: str, topic: str) -> tuple[str, str] | None:
    base_prefix = f"{normalize_topic_prefix(prefix)}/sites/"
    if not topic.startswith(base_prefix):
        return None

    remainder = topic[len(base_prefix) :]
    parts = remainder.split("/")
    if len(parts) < 2:
        return None

    site_id = parts[0]
    channel = "/".join(parts[1:])
    return site_id, channel
