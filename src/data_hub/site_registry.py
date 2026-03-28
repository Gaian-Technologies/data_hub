"""SQLite-backed registry for enrollment invites and persisted site records."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from pathlib import Path
import sqlite3

from .config import Settings
from .models import InviteCreateRequest, InviteIssueResponse, InviteRecord, SiteRegistration
from .protocol import utcnow
from .security import generate_enrollment_token, hash_secret, normalize_site_id


class InviteValidationError(Exception):
    """Raised when an enrollment token is invalid or cannot be used."""


class SiteRegistrationError(Exception):
    """Raised when a site registration operation fails."""


class SiteNotFoundError(Exception):
    """Raised when a site cannot be found."""

class SiteRegistry:
    """Persist invites and site registrations outside the broker runtime."""

    def __init__(self, settings: Settings) -> None:
        self._db_path = Path(settings.registry_db_file)
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        await asyncio.to_thread(self._initialize)

    async def create_invite(self, request: InviteCreateRequest) -> InviteIssueResponse:
        """Issue a new enrollment token and store only its hash."""

        enrollment_token = generate_enrollment_token()
        invite_id = hash_secret(f"{enrollment_token}:{utcnow().isoformat()}")[:24]
        created_at = utcnow()
        expires_at = (
            created_at + timedelta(hours=request.expires_in_hours)
            if request.expires_in_hours is not None
            else None
        )
        payload = InviteIssueResponse(
            invite_id=invite_id,
            enrollment_token=enrollment_token,
            note=request.note.strip(),
            site_metadata=request.site_metadata,
            max_uses=request.max_uses,
            used_count=0,
            created_at=created_at,
            expires_at=expires_at,
            revoked_at=None,
            last_used_at=None,
        )

        async with self._lock:
            await asyncio.to_thread(self._insert_invite, payload)

        return payload

    async def get_invite_for_enrollment(self, enrollment_token: str) -> InviteRecord:
        invite_hash = hash_secret(enrollment_token.strip())

        async with self._lock:
            payload = await asyncio.to_thread(self._fetch_invite_by_hash, invite_hash)

        if payload is None:
            raise InviteValidationError("invalid_invite")

        invite = InviteRecord.model_validate(payload)
        if invite.revoked_at is not None:
            raise InviteValidationError("invite_revoked")
        if invite.expires_at is not None and invite.expires_at <= utcnow():
            raise InviteValidationError("invite_expired")
        if invite.max_uses is not None and invite.used_count >= invite.max_uses:
            raise InviteValidationError("invite_exhausted")
        return invite

    async def mark_invite_used(self, invite_id: str) -> None:
        async with self._lock:
            await asyncio.to_thread(self._mark_invite_used_sync, invite_id, utcnow().isoformat())

    async def create_site(
        self,
        *,
        site_id: str,
        mqtt_username: str,
        credential_version: int,
        invite_id: str | None,
        site_metadata: dict[str, str],
    ) -> SiteRegistration:
        normalized_site_id = normalize_site_id(site_id)
        now = utcnow()
        registration = SiteRegistration(
            site_id=normalized_site_id,
            mqtt_username=mqtt_username,
            credential_version=credential_version,
            site_metadata=site_metadata,
            created_at=now,
            updated_at=now,
            revoked_at=None,
            invite_id=invite_id,
        )

        async with self._lock:
            try:
                await asyncio.to_thread(self._insert_site, registration)
            except sqlite3.IntegrityError as err:
                raise SiteRegistrationError("site_already_exists") from err

        return registration

    async def get_site(self, site_id: str) -> SiteRegistration | None:
        normalized_site_id = normalize_site_id(site_id)
        async with self._lock:
            payload = await asyncio.to_thread(self._fetch_site, normalized_site_id)
        if payload is None:
            return None
        return SiteRegistration.model_validate(payload)

    async def require_site(self, site_id: str) -> SiteRegistration:
        site = await self.get_site(site_id)
        if site is None:
            raise SiteNotFoundError(site_id)
        if site.revoked_at is not None:
            raise SiteRegistrationError("site_revoked")
        return site

    async def list_sites(self) -> list[SiteRegistration]:
        async with self._lock:
            rows = await asyncio.to_thread(self._list_sites_sync)
        return [SiteRegistration.model_validate(row) for row in rows]

    async def revoke_site(self, site_id: str) -> SiteRegistration:
        site = await self.require_site(site_id)
        revoked_at = utcnow()
        async with self._lock:
            await asyncio.to_thread(self._revoke_site_sync, site.site_id, revoked_at.isoformat())
        return site.model_copy(update={"revoked_at": revoked_at, "updated_at": revoked_at})

    async def purge_site(self, site_id: str) -> SiteRegistration:
        normalized_site_id = normalize_site_id(site_id)
        site = await self.get_site(normalized_site_id)
        if site is None:
            raise SiteNotFoundError(normalized_site_id)
        async with self._lock:
            await asyncio.to_thread(self._delete_site_sync, normalized_site_id)
        return site

    async def rotate_site_credentials(self, site_id: str) -> SiteRegistration:
        site = await self.require_site(site_id)
        rotated_at = utcnow()
        rotated = site.model_copy(
            update={
                "credential_version": site.credential_version + 1,
                "updated_at": rotated_at,
            }
        )
        async with self._lock:
            await asyncio.to_thread(
                self._rotate_site_credentials_sync,
                rotated.site_id,
                rotated.credential_version,
                rotated.updated_at.isoformat(),
            )
        return rotated

    async def touch_site(self, site_id: str) -> None:
        updated_at = utcnow().isoformat()
        async with self._lock:
            await asyncio.to_thread(self._touch_site_sync, normalize_site_id(site_id), updated_at)

    def _initialize(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._db_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS invites (
                    invite_id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    note TEXT NOT NULL,
                    site_metadata_json TEXT NOT NULL DEFAULT '{}',
                    max_uses INTEGER,
                    used_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    expires_at TEXT,
                    revoked_at TEXT,
                    last_used_at TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sites (
                    site_id TEXT PRIMARY KEY,
                    mqtt_username TEXT NOT NULL UNIQUE,
                    credential_version INTEGER NOT NULL DEFAULT 1,
                    site_metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    revoked_at TEXT,
                    invite_id TEXT
                )
                """
            )
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(sites)").fetchall()
            }
            if "credential_version" not in columns:
                connection.execute(
                    "ALTER TABLE sites ADD COLUMN credential_version INTEGER NOT NULL DEFAULT 1"
                )
            if "site_metadata_json" not in columns:
                connection.execute(
                    "ALTER TABLE sites ADD COLUMN site_metadata_json TEXT NOT NULL DEFAULT '{}'"
                )
            invite_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(invites)").fetchall()
            }
            if "site_metadata_json" not in invite_columns:
                connection.execute(
                    "ALTER TABLE invites ADD COLUMN site_metadata_json TEXT NOT NULL DEFAULT '{}'"
                )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _insert_invite(self, invite: InviteIssueResponse) -> None:
        with self._connect() as connection:
            # Enrollment tokens are operator-facing secrets, so the registry keeps
            # only a hash and never stores the raw token.
            connection.execute(
                """
                INSERT INTO invites (
                    invite_id,
                    token_hash,
                    note,
                    site_metadata_json,
                    max_uses,
                    used_count,
                    created_at,
                    expires_at,
                    revoked_at,
                    last_used_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    invite.invite_id,
                    hash_secret(invite.enrollment_token),
                    invite.note,
                    json.dumps(invite.site_metadata, sort_keys=True, separators=(",", ":")),
                    invite.max_uses,
                    invite.used_count,
                    invite.created_at.isoformat(),
                    invite.expires_at.isoformat() if invite.expires_at else None,
                    invite.revoked_at.isoformat() if invite.revoked_at else None,
                    invite.last_used_at.isoformat() if invite.last_used_at else None,
                ),
            )
            connection.commit()

    def _fetch_invite_by_hash(self, invite_hash: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT invite_id, note, site_metadata_json, max_uses, used_count, created_at,
                       expires_at, revoked_at, last_used_at
                FROM invites
                WHERE token_hash = ?
                """,
                (invite_hash,),
            ).fetchone()
        return self._row_to_invite(row)

    def _mark_invite_used_sync(self, invite_id: str, used_at: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE invites
                SET used_count = used_count + 1, last_used_at = ?
                WHERE invite_id = ?
                """,
                (used_at, invite_id),
            )
            connection.commit()

    def _insert_site(self, registration: SiteRegistration) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sites (
                    site_id,
                    mqtt_username,
                    credential_version,
                    site_metadata_json,
                    created_at,
                    updated_at,
                    revoked_at,
                    invite_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    registration.site_id,
                    registration.mqtt_username,
                    registration.credential_version,
                    json.dumps(registration.site_metadata, sort_keys=True, separators=(",", ":")),
                    registration.created_at.isoformat(),
                    registration.updated_at.isoformat(),
                    registration.revoked_at.isoformat() if registration.revoked_at else None,
                    registration.invite_id,
                ),
            )
            connection.commit()

    def _fetch_site(self, site_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT site_id, mqtt_username, credential_version, site_metadata_json,
                       created_at, updated_at, revoked_at, invite_id
                FROM sites
                WHERE site_id = ?
                """,
                (site_id,),
            ).fetchone()
        return self._row_to_site(row)

    def _list_sites_sync(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT site_id, mqtt_username, credential_version, site_metadata_json,
                       created_at, updated_at, revoked_at, invite_id
                FROM sites
                ORDER BY site_id ASC
                """
            ).fetchall()
        return [self._row_to_site(row) for row in rows if row is not None]

    def _revoke_site_sync(self, site_id: str, revoked_at: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE sites
                SET revoked_at = ?, updated_at = ?
                WHERE site_id = ?
                """,
                (revoked_at, revoked_at, site_id),
            )
            connection.commit()

    def _delete_site_sync(self, site_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                DELETE FROM sites
                WHERE site_id = ?
                """,
                (site_id,),
            )
            connection.commit()

    def _rotate_site_credentials_sync(self, site_id: str, credential_version: int, updated_at: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE sites
                SET credential_version = ?, updated_at = ?
                WHERE site_id = ?
                """,
                (credential_version, updated_at, site_id),
            )
            connection.commit()

    def _touch_site_sync(self, site_id: str, updated_at: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE sites
                SET updated_at = ?
                WHERE site_id = ?
                """,
                (updated_at, site_id),
            )
            connection.commit()

    def _row_to_invite(self, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        return {
            "invite_id": row["invite_id"],
            "note": row["note"],
            "site_metadata": self._decode_site_metadata(row["site_metadata_json"]),
            "max_uses": row["max_uses"],
            "used_count": row["used_count"],
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "revoked_at": row["revoked_at"],
            "last_used_at": row["last_used_at"],
        }

    def _row_to_site(self, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        return {
            "site_id": row["site_id"],
            "mqtt_username": row["mqtt_username"],
            "credential_version": row["credential_version"],
            "site_metadata": self._decode_site_metadata(row["site_metadata_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "revoked_at": row["revoked_at"],
            "invite_id": row["invite_id"],
        }

    def _decode_site_metadata(self, raw_value: str | None) -> dict[str, str]:
        if not raw_value:
            return {}
        try:
            decoded = json.loads(raw_value)
        except json.JSONDecodeError:
            return {}
        if not isinstance(decoded, dict):
            return {}
        return {str(key): str(value) for key, value in decoded.items()}
