from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from .config import Settings

LOGGER = logging.getLogger(__name__)

AUTHENTICATOR_ID = "password_based:built_in_database"


class EmqxAdminError(Exception):
    """Raised when EMQX management operations fail."""


class EmqxAdminClient:
    def __init__(self, settings: Settings) -> None:
        self._client = httpx.AsyncClient(base_url=settings.emqx_api_url, timeout=10.0)
        self._username = settings.emqx_api_username
        self._password = settings.emqx_api_password
        self._token: str | None = None

    async def start(self) -> None:
        await self.wait_until_ready()

    async def stop(self) -> None:
        await self._client.aclose()

    async def wait_until_ready(self) -> None:
        last_error: Exception | None = None
        for _attempt in range(30):
            try:
                response = await self._request(
                    "GET",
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
        existing = await self._request("GET", f"/authentication/{AUTHENTICATOR_ID}/users/{user_id}")
        if existing.status_code == 200:
            response = await self._request(
                "PUT",
                f"/authentication/{AUTHENTICATOR_ID}/users/{user_id}",
                json={"password": password, "is_superuser": is_superuser},
            )
        elif existing.status_code == 404:
            response = await self._request(
                "POST",
                f"/authentication/{AUTHENTICATOR_ID}/users",
                json={"user_id": user_id, "password": password, "is_superuser": is_superuser},
            )
        else:
            self._raise_for_status(existing, "lookup_user")
            return

        self._raise_for_status(response, "ensure_user")

    async def delete_user(self, user_id: str) -> None:
        response = await self._request("DELETE", f"/authentication/{AUTHENTICATOR_ID}/users/{user_id}")
        if response.status_code in {204, 404}:
            return
        self._raise_for_status(response, "delete_user")

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        await self._ensure_token()
        response = await self._client.request(method, path, headers=self._auth_headers(), **kwargs)
        if response.status_code == 401:
            self._token = None
            await self._ensure_token()
            response = await self._client.request(method, path, headers=self._auth_headers(), **kwargs)
        return response

    async def _ensure_token(self) -> None:
        if self._token is not None:
            return

        response = await self._client.post(
            "/login",
            json={"username": self._username, "password": self._password},
        )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            raise EmqxAdminError(f"login_failed:{response.status_code}") from err

        payload = response.json()
        token = payload.get("token")
        if not token:
            raise EmqxAdminError("login_failed:missing_token")
        self._token = token

    def _auth_headers(self) -> dict[str, str]:
        if self._token is None:
            return {}
        return {"Authorization": f"Bearer {self._token}"}

    def _raise_for_status(self, response: httpx.Response, action: str) -> None:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            raise EmqxAdminError(f"{action}_failed:{response.status_code}") from err
