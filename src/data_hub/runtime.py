from __future__ import annotations

from .bus import EventBus
from .config import Settings
from .emqx_admin import EmqxAdminClient
from .influx_writer import InfluxWriter
from .models import (
    CommandRequest,
    DesiredConfig,
    DesiredConfigPatch,
    EnrollmentRequest,
    EnrollmentResponse,
    InviteCreateRequest,
    InviteIssueResponse,
    SiteCredentialRotationResponse,
    SiteStatus,
)
from .mqtt_service import MqttService
from .protocol import utcnow
from .security import generate_password, generate_site_id, normalize_site_id
from .site_registry import InviteValidationError, SiteRegistry, SiteRegistrationError
from .state_store import StateStore


class HubRuntime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.event_bus = EventBus()
        self.state_store = StateStore(settings)
        self.site_registry = SiteRegistry(settings)
        self.emqx_admin = EmqxAdminClient(settings)
        self.influx_writer = InfluxWriter(settings)
        self.mqtt_service = MqttService(
            settings=settings,
            state_store=self.state_store,
            event_bus=self.event_bus,
            influx_writer=self.influx_writer,
        )

    async def start(self) -> None:
        await self.site_registry.start()
        await self.state_store.load()
        await self.emqx_admin.start()
        await self.emqx_admin.ensure_user(self.settings.mqtt_username, self.settings.mqtt_password)
        await self.influx_writer.start()
        await self.mqtt_service.start()

    async def stop(self) -> None:
        await self.mqtt_service.stop()
        await self.influx_writer.stop()
        await self.emqx_admin.stop()

    async def issue_invite(self, request: InviteCreateRequest) -> InviteIssueResponse:
        return await self.site_registry.create_invite(request)

    async def enroll_site(
        self,
        request: EnrollmentRequest,
        *,
        request_base_url: str | None = None,
    ) -> EnrollmentResponse:
        invite = await self.site_registry.get_invite_for_enrollment(request.enrollment_token)
        requested_site_id = normalize_site_id(request.site_id) if request.site_id else None
        existing_site = await self.site_registry.get_site(requested_site_id) if requested_site_id else None

        if existing_site is not None and existing_site.revoked_at is None:
            password = generate_password()
            await self.emqx_admin.ensure_user(existing_site.mqtt_username, password)
            await self.site_registry.mark_invite_used(invite.invite_id)
            await self.site_registry.touch_site(existing_site.site_id)
            desired = await self.state_store.ensure_default_desired(
                existing_site.site_id,
                commands_enabled=existing_site.commands_allowed,
            )
            if desired is not None and self.mqtt_service.is_connected:
                await self.mqtt_service.publish_desired(desired)
            return self._build_enrollment_response(
                site_id=existing_site.site_id,
                mqtt_username=existing_site.mqtt_username,
                mqtt_password=password,
                commands_allowed=existing_site.commands_allowed,
                request_base_url=request_base_url,
            )

        site_id = requested_site_id or await self._generate_unique_site_id()
        password = generate_password()
        await self.emqx_admin.ensure_user(site_id, password)

        try:
            site = await self.site_registry.create_site(
                site_id=site_id,
                mqtt_username=site_id,
                commands_allowed=invite.commands_allowed,
                invite_id=invite.invite_id,
            )
        except Exception:
            await self.emqx_admin.delete_user(site_id)
            raise

        await self.site_registry.mark_invite_used(invite.invite_id)
        desired = await self.state_store.ensure_default_desired(
            site.site_id,
            commands_enabled=site.commands_allowed,
        )
        if desired is not None and self.mqtt_service.is_connected:
            await self.mqtt_service.publish_desired(desired)

        return self._build_enrollment_response(
            site_id=site.site_id,
            mqtt_username=site.mqtt_username,
            mqtt_password=password,
            commands_allowed=site.commands_allowed,
            request_base_url=request_base_url,
        )

    async def rotate_site_credentials(self, site_id: str) -> SiteCredentialRotationResponse:
        site = await self.site_registry.require_site(site_id)
        password = generate_password()
        await self.emqx_admin.ensure_user(site.mqtt_username, password)
        await self.site_registry.touch_site(site.site_id)
        return SiteCredentialRotationResponse(
            site_id=site.site_id,
            mqtt_username=site.mqtt_username,
            mqtt_password=password,
            rotated_at=utcnow(),
        )

    async def revoke_site(self, site_id: str) -> DesiredConfig:
        site = await self.site_registry.revoke_site(site_id)
        await self.emqx_admin.delete_user(site.mqtt_username)
        desired = await self.state_store.disable_site(site.site_id)
        if self.mqtt_service.is_connected:
            await self.mqtt_service.publish_desired(desired)
        return desired

    async def update_site_desired(self, site_id: str, patch: DesiredConfigPatch) -> DesiredConfig:
        site = await self.site_registry.require_site(site_id)
        if patch.commands_enabled and not site.commands_allowed:
            raise SiteRegistrationError("commands_not_allowed_for_site")
        desired = await self.state_store.update_desired(site.site_id, patch)
        if self.mqtt_service.is_connected:
            await self.mqtt_service.publish_desired(desired)
        return desired

    async def dispatch_command(self, command: CommandRequest) -> CommandRequest:
        await self.site_registry.require_site(command.site_id)
        desired = await self.state_store.get_desired(command.site_id)
        if desired is None or not desired.commands_enabled:
            raise SiteRegistrationError("commands_disabled_for_site")
        await self.mqtt_service.publish_command(command)
        return command

    async def list_site_statuses(self) -> list[SiteStatus]:
        state_statuses = {status.site_id: status for status in await self.state_store.list_site_statuses()}
        registrations = {site.site_id: site for site in await self.site_registry.list_sites()}
        site_ids = sorted(set(state_statuses) | set(registrations))
        return [
            SiteStatus(
                site_id=site_id,
                registration=registrations.get(site_id),
                desired=state_statuses.get(site_id).desired if site_id in state_statuses else None,
                runtime=state_statuses.get(site_id).runtime if site_id in state_statuses else None,
            )
            for site_id in site_ids
        ]

    async def known_site_count(self) -> int:
        return len(await self.list_site_statuses())

    async def _generate_unique_site_id(self) -> str:
        while True:
            site_id = generate_site_id()
            if await self.site_registry.get_site(site_id) is None:
                return site_id

    def _build_enrollment_response(
        self,
        *,
        site_id: str,
        mqtt_username: str,
        mqtt_password: str,
        commands_allowed: bool,
        request_base_url: str | None,
    ) -> EnrollmentResponse:
        return EnrollmentResponse(
            site_id=site_id,
            mqtt_host=self.settings.resolve_public_mqtt_host(request_base_url),
            mqtt_port=self.settings.mqtt_public_port,
            mqtt_transport=self.settings.mqtt_transport,
            mqtt_topic_prefix=self.settings.mqtt_topic_prefix,
            mqtt_username=mqtt_username,
            mqtt_password=mqtt_password,
            hub_url=self.settings.resolve_public_api_url(request_base_url),
            commands_allowed=commands_allowed,
        )
