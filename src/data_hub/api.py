from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .models import (
    CommandDispatchRequest,
    CommandRequest,
    DesiredConfigPatch,
    EnrollmentRequest,
    HealthResponse,
    InviteCreateRequest,
)
from .protocol import ALLOWED_COMMAND_SERVICES, utcnow
from .runtime import HubRuntime
from .site_registry import InviteValidationError, SiteNotFoundError, SiteRegistrationError


def get_runtime(request: Request) -> HubRuntime:
    return request.app.state.runtime


def require_admin(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    runtime = get_runtime(request)
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"error": "missing_admin_token"})

    presented_token = authorization.removeprefix("Bearer ").strip()
    if presented_token == runtime.settings.admin_token:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"error": "invalid_admin_token"})


def _dump_json(model: BaseModel) -> dict:
    return model.model_dump(mode="json", by_alias=True)


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        runtime = get_runtime(request)
        return HealthResponse(
            status="ok",
            mqtt_connected=runtime.mqtt_service.is_connected,
            influx_ready=runtime.influx_writer.is_ready,
            known_sites=await runtime.known_site_count(),
        )

    @router.post("/api/v1/enrollment")
    async def enroll_site(body: EnrollmentRequest, request: Request) -> dict:
        runtime = get_runtime(request)
        try:
            enrollment = await runtime.enroll_site(body)
        except InviteValidationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        except SiteRegistrationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        return _dump_json(enrollment)

    @router.post("/api/v1/admin/invites")
    async def create_invite(body: InviteCreateRequest, request: Request, _admin: None = Depends(require_admin)) -> dict:
        runtime = get_runtime(request)
        invite = await runtime.issue_invite(body)
        return _dump_json(invite)

    @router.get("/api/v1/sites")
    async def list_sites(request: Request, _admin: None = Depends(require_admin)) -> list[dict]:
        runtime = get_runtime(request)
        return [_dump_json(site) for site in await runtime.list_site_statuses()]

    @router.put("/api/v1/sites/{site_id}/desired")
    async def set_desired(
        site_id: str,
        patch: DesiredConfigPatch,
        request: Request,
        _admin: None = Depends(require_admin),
    ) -> dict:
        runtime = get_runtime(request)
        try:
            desired = await runtime.update_site_desired(site_id, patch)
        except SiteNotFoundError as err:
            raise HTTPException(status_code=404, detail={"error": "site_not_found"}) from err
        except SiteRegistrationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        return _dump_json(desired)

    @router.post("/api/v1/sites/{site_id}/commands")
    async def send_command(
        site_id: str,
        body: CommandDispatchRequest,
        request: Request,
        _admin: None = Depends(require_admin),
    ) -> dict:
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
        try:
            dispatched = await runtime.dispatch_command(command)
        except SiteNotFoundError as err:
            raise HTTPException(status_code=404, detail={"error": "site_not_found"}) from err
        except SiteRegistrationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        return _dump_json(dispatched)

    @router.post("/api/v1/sites/{site_id}/credentials/rotate")
    async def rotate_credentials(
        site_id: str,
        request: Request,
        _admin: None = Depends(require_admin),
    ) -> dict:
        runtime = get_runtime(request)
        try:
            rotated = await runtime.rotate_site_credentials(site_id)
        except SiteNotFoundError as err:
            raise HTTPException(status_code=404, detail={"error": "site_not_found"}) from err
        except SiteRegistrationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        return _dump_json(rotated)

    @router.delete("/api/v1/sites/{site_id}")
    async def revoke_site(site_id: str, request: Request, _admin: None = Depends(require_admin)) -> dict:
        runtime = get_runtime(request)
        try:
            desired = await runtime.revoke_site(site_id)
        except SiteNotFoundError as err:
            raise HTTPException(status_code=404, detail={"error": "site_not_found"}) from err
        except SiteRegistrationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        return _dump_json(desired)

    @router.delete("/api/v1/sites/{site_id}/purge")
    async def purge_site(site_id: str, request: Request, _admin: None = Depends(require_admin)) -> dict:
        runtime = get_runtime(request)
        try:
            purged = await runtime.purge_site(site_id)
        except SiteNotFoundError as err:
            raise HTTPException(status_code=404, detail={"error": "site_not_found"}) from err
        except SiteRegistrationError as err:
            raise HTTPException(status_code=400, detail={"error": str(err)}) from err
        return _dump_json(purged)

    @router.get("/api/v1/protocol")
    async def get_protocol() -> dict:
        return {
            "auth": {
                "managed_enrollment_endpoint": "/api/v1/enrollment",
                "manual_auth_mode": "mqtt_username_password_over_tls",
                "admin_auth_mode": "bearer_token",
            },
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
    async def event_stream(request: Request, _admin: None = Depends(require_admin)) -> StreamingResponse:
        runtime = get_runtime(request)

        async def stream() -> AsyncIterator[str]:
            async with runtime.event_bus.subscribe() as queue:
                snapshot = {
                    "sites": [_dump_json(site) for site in await runtime.list_site_statuses()]
                }
                snapshot_payload = json.dumps(snapshot, sort_keys=True)
                yield "event: snapshot\ndata: " + snapshot_payload + "\n\n"

                while True:
                    if await request.is_disconnected():
                        break

                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
                        continue

                    event_payload = json.dumps(_dump_json(event), sort_keys=True)
                    yield "event: " + event.event_type + "\ndata: " + event_payload + "\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    return router
