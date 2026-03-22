from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from .models import CommandDispatchRequest, CommandRequest, DesiredConfigPatch, HealthResponse
from .protocol import ALLOWED_COMMAND_SERVICES, utcnow
from .runtime import HubRuntime


def get_runtime(request: Request) -> HubRuntime:
    return request.app.state.runtime


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        runtime = get_runtime(request)
        return HealthResponse(
            status="ok",
            mqtt_connected=runtime.mqtt_service.is_connected,
            known_sites=await runtime.state_store.count_sites(),
        )

    @router.get("/api/v1/sites")
    async def list_sites(request: Request) -> list[dict]:
        runtime = get_runtime(request)
        return [site.model_dump(mode="json") for site in await runtime.state_store.list_site_statuses()]

    @router.put("/api/v1/sites/{site_id}/desired")
    async def set_desired(site_id: str, patch: DesiredConfigPatch, request: Request) -> dict:
        runtime = get_runtime(request)
        desired = await runtime.state_store.update_desired(site_id, patch)
        await runtime.mqtt_service.publish_desired(desired)
        return desired.model_dump(mode="json")

    @router.post("/api/v1/sites/{site_id}/commands")
    async def send_command(site_id: str, body: CommandDispatchRequest, request: Request) -> dict:
        runtime = get_runtime(request)

        if body.service not in ALLOWED_COMMAND_SERVICES:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "service_not_allowed",
                    "allowed_services": sorted(ALLOWED_COMMAND_SERVICES),
                },
            )

        command = CommandRequest(
            site_id=site_id,
            command_id=str(uuid.uuid4()),
            entity_id=body.entity_id,
            service=body.service,
            service_data=body.service_data,
            issued_at=utcnow(),
        )
        await runtime.mqtt_service.publish_command(command)
        return command.model_dump(mode="json")

    @router.get("/api/v1/protocol")
    async def get_protocol() -> dict:
        return {
            "allowed_command_services": sorted(ALLOWED_COMMAND_SERVICES),
            "topic_prefix_shape": "<topic_prefix>/sites/<site_id>/<channel>",
            "channels": [
                "telemetry",
                "desired",
                "reported",
                "heartbeat",
                "commands/request",
                "commands/ack",
            ],
        }

    @router.get("/api/v1/events/stream")
    async def event_stream(request: Request) -> StreamingResponse:
        runtime = get_runtime(request)

        async def stream() -> AsyncIterator[str]:
            async with runtime.event_bus.subscribe() as queue:
                snapshot = {
                    "sites": [site.model_dump(mode="json") for site in await runtime.state_store.list_site_statuses()]
                }
                yield f"event: snapshot\ndata: {json.dumps(snapshot, sort_keys=True)}\n\n"

                while True:
                    if await request.is_disconnected():
                        break

                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
                        continue

                    yield (
                        f"event: {event.event_type}\n"
                        f"data: {json.dumps(event.model_dump(mode='json'), sort_keys=True)}\n\n"
                    )

        return StreamingResponse(stream(), media_type="text/event-stream")

    return router
