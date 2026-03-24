"""MQTT client for consuming site traffic and publishing hub control messages."""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
from typing import Any

from paho.mqtt import client as mqtt

from .bus import EventBus
from .config import Settings
from .influx_writer import InfluxWriter
from .models import CommandAck, CommandRequest, DesiredConfig, Heartbeat, ReportedState, TelemetryBatch
from .protocol import (
    command_ack_subscription,
    command_request_topic,
    desired_topic,
    heartbeat_subscription,
    parse_site_channel,
    reported_subscription,
    telemetry_subscription,
)
from .state_store import StateStore

LOGGER = logging.getLogger(__name__)

class MqttService:
    """Bridge EMQX topics into hub state, events, and telemetry persistence."""

    def __init__(
        self,
        settings: Settings,
        state_store: StateStore,
        event_bus: EventBus,
        influx_writer: InfluxWriter,
    ) -> None:
        self._settings = settings
        self._state_store = state_store
        self._event_bus = event_bus
        self._influx_writer = influx_writer
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: mqtt.Client | None = None
        self._connected = asyncio.Event()

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._client = self._build_client()
        await asyncio.to_thread(self._connect_sync)

    async def stop(self) -> None:
        if self._client is None:
            return
        await asyncio.to_thread(self._disconnect_sync)

    async def publish_desired(self, desired: DesiredConfig) -> None:
        payload = desired.model_dump(mode="json", by_alias=True)
        await self.publish_json(desired_topic(self._settings.mqtt_topic_prefix, desired.site_id), payload, retain=True)
        await self._event_bus.publish("desired_config", payload)

    async def publish_command(self, command: CommandRequest) -> None:
        payload = command.model_dump(mode="json", by_alias=True)
        await self.publish_json(
            command_request_topic(self._settings.mqtt_topic_prefix, command.site_id),
            payload,
            retain=False,
        )
        await self._event_bus.publish("command_request", payload)

    async def publish_json(
        self,
        topic: str,
        payload: dict[str, Any],
        *,
        retain: bool,
        qos: int = 1,
    ) -> None:
        if self._client is None:
            raise RuntimeError("MQTT client has not been started")

        if not self._connected.is_set():
            raise RuntimeError("MQTT client is not connected")

        raw_payload = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        await asyncio.to_thread(self._publish_sync, topic, raw_payload, qos, retain)

    def _build_client(self) -> mqtt.Client:
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self._settings.mqtt_client_id,
            protocol=mqtt.MQTTv5,
            transport="tcp",
        )
        client.enable_logger(LOGGER)
        client.tls_set_context(ssl.create_default_context())
        client.tls_insecure_set(False)
        client.username_pw_set(self._settings.mqtt_username, self._settings.mqtt_password)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        return client

    def _connect_sync(self) -> None:
        assert self._client is not None
        self._client.connect(self._settings.mqtt_host, self._settings.mqtt_port, keepalive=60)
        self._client.loop_start()

    def _disconnect_sync(self) -> None:
        assert self._client is not None
        try:
            self._client.disconnect()
        finally:
            self._client.loop_stop()
            self._connected.clear()

    def _publish_sync(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        assert self._client is not None
        message = self._client.publish(topic, payload=payload, qos=qos, retain=retain)
        message.wait_for_publish()
        if message.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"MQTT publish failed with rc={message.rc}")

    def _subscribe_sync(self) -> None:
        assert self._client is not None
        subscriptions = [
            (telemetry_subscription(self._settings.mqtt_topic_prefix), 1),
            (reported_subscription(self._settings.mqtt_topic_prefix), 1),
            (heartbeat_subscription(self._settings.mqtt_topic_prefix), 1),
            (command_ack_subscription(self._settings.mqtt_topic_prefix), 1),
        ]
        for topic, qos in subscriptions:
            result, _mid = self._client.subscribe(topic, qos=qos)
            if result != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"MQTT subscribe failed for {topic} with rc={result}")

    def _on_connect(
        self,
        _client: mqtt.Client,
        _userdata: Any,
        _flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None,
    ) -> None:
        reason_value = self._reason_code_value(reason_code)
        if reason_value != 0:
            LOGGER.error("MQTT connection failed with reason code %s", reason_code)
            return

        if self._loop is None:
            return

        asyncio.run_coroutine_threadsafe(self._handle_connect(), self._loop)

    def _on_disconnect(
        self,
        _client: mqtt.Client,
        _userdata: Any,
        _disconnect_flags: mqtt.DisconnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None,
    ) -> None:
        if self._loop is None:
            return

        asyncio.run_coroutine_threadsafe(self._handle_disconnect(self._reason_code_value(reason_code)), self._loop)

    def _reason_code_value(self, reason_code: mqtt.ReasonCode | int) -> int:
        value = getattr(reason_code, "value", reason_code)
        return int(value)

    def _on_message(self, _client: mqtt.Client, _userdata: Any, message: mqtt.MQTTMessage) -> None:
        if self._loop is None:
            return

        asyncio.run_coroutine_threadsafe(
            self._handle_message(message.topic, message.payload),
            self._loop,
        )

    async def _handle_connect(self) -> None:
        self._connected.set()
        await asyncio.to_thread(self._subscribe_sync)
        for desired in await self._state_store.list_desired_configs():
            await self.publish_desired(desired)
        await self._event_bus.publish("broker_connection", {"connected": True})

    async def _handle_disconnect(self, reason_code: int) -> None:
        self._connected.clear()
        await self._event_bus.publish("broker_connection", {"connected": False, "reason_code": reason_code})

    async def _handle_message(self, topic: str, payload: bytes) -> None:
        parsed = parse_site_channel(self._settings.mqtt_topic_prefix, topic)
        if parsed is None:
            LOGGER.warning("Ignoring message on unexpected topic %s", topic)
            return

        site_id, channel = parsed
        # The first valid site message lazily creates the desired config so every
        # enrolled site gets a durable control document even before an admin edit.
        maybe_default_desired = await self._state_store.ensure_default_desired(site_id)
        if maybe_default_desired is not None:
            await self.publish_desired(maybe_default_desired)

        try:
            raw_message = payload.decode("utf-8")
        except UnicodeDecodeError:
            LOGGER.warning("Ignoring non-UTF8 message on topic %s", topic)
            return

        try:
            if channel == "telemetry":
                telemetry = TelemetryBatch.model_validate_json(raw_message)
                await self._state_store.record_telemetry(telemetry)
                await self._influx_writer.write_telemetry(telemetry)
                await self._event_bus.publish("telemetry", telemetry.model_dump(mode="json", by_alias=True))
                return

            if channel == "reported":
                reported = ReportedState.model_validate_json(raw_message)
                await self._state_store.record_reported(reported)
                await self._event_bus.publish("reported_state", reported.model_dump(mode="json", by_alias=True))
                return

            if channel == "heartbeat":
                heartbeat = Heartbeat.model_validate_json(raw_message)
                await self._state_store.record_heartbeat(heartbeat)
                await self._event_bus.publish("heartbeat", heartbeat.model_dump(mode="json", by_alias=True))
                return

            if channel == "commands/ack":
                ack = CommandAck.model_validate_json(raw_message)
                await self._state_store.record_command_ack(ack)
                await self._event_bus.publish("command_ack", ack.model_dump(mode="json", by_alias=True))
                return

            LOGGER.warning("Ignoring unhandled channel %s for topic %s", channel, topic)
        except Exception:
            LOGGER.exception("Failed to process MQTT message from topic %s", topic)
