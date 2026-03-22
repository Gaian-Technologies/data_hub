from __future__ import annotations

from .bus import EventBus
from .config import Settings
from .influx_writer import InfluxWriter
from .mqtt_service import MqttService
from .state_store import StateStore


class HubRuntime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.event_bus = EventBus()
        self.state_store = StateStore(settings)
        self.influx_writer = InfluxWriter(settings)
        self.mqtt_service = MqttService(
            settings=settings,
            state_store=self.state_store,
            event_bus=self.event_bus,
            influx_writer=self.influx_writer,
        )

    async def start(self) -> None:
        await self.state_store.load()
        await self.influx_writer.start()
        await self.mqtt_service.start()

    async def stop(self) -> None:
        await self.mqtt_service.stop()
        await self.influx_writer.stop()
