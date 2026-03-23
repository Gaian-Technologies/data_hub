from __future__ import annotations

import asyncio
import logging

import httpx

from .config import Settings

LOGGER = logging.getLogger(__name__)

AUTHENTICATOR_ID = "password_based:built_in_database"


class EmqxAdminError(Exception):
    """Raised when EMQX management operations fail."""


class EmqxAdminClient:
    def __init__(self, settings: Settings) -> None:
        self._client = httpx.AsyncClient(
            base_url=settings.emqx_api_url,
            auth=(settings.emqx_api_username, settings.emqx_api_password),
            timeout=10.0,
        )

    async def start(self) -> None:
        await self.wait_until_ready()

    async def stop(self) -> None:
        await self._client.aclose()

    async def wait_until_ready(self) -> None:
        last_error: Exception | None = None
        for _attempt in range(30):
            try:
                response = await self._client.get(
                    f"/authentication/{AUTHENTICATOR_ID}/users",
                    params={"page": 1, "limit": 1},
                )
                if response.status_code == 200:
                    return
                if response.status_code == 404:
                    raise EmqxAdminError("built_in_database_authenticator_not_configured")
                response.raise_for_status()
                return
            except Exception as err:
                last_error = err
                LOGGER.debug("Waiting for EMQX management API to become ready", exc_info=True)
                await asyncio.sleep(1)
        raise EmqxAdminError("timed_out_waiting_for_emqx") from last_error

    async def ensure_user(self, user_id: str, password: str, *, is_superuser: bool = False) -> None:
        existing = await self._client.get(f"/authentication/{AUTHENTICATOR_ID}/users/{user_id}")
        if existing.status_code == 200:
            response = await self._client.put(
                f"/authentication/{AUTHENTICATOR_ID}/users/{user_id}",
                json={"password": password, "is_superuser": is_superuser},
            )
        elif existing.status_code == 404:
            response = await self._client.post(
                f"/authentication/{AUTHENTICATOR_ID}/users",
                json={"user_id": user_id, "password": password, "is_superuser": is_superuser},
            )
        else:
            self._raise_for_status(existing, "lookup_user")
            return

        self._raise_for_status(response, "ensure_user")

    async def delete_user(self, user_id: str) -> None:
        response = await self._client.delete(f"/authentication/{AUTHENTICATOR_ID}/users/{user_id}")
        if response.status_code in {204, 404}:
            return
        self._raise_for_status(response, "delete_user")

    def _raise_for_status(self, response: httpx.Response, action: str) -> None:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            raise EmqxAdminError(f"{action}_failed:{response.status_code}") from err
