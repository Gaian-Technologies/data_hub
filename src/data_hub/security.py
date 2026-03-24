from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate_enrollment_token() -> str:
    raw = secrets.token_hex(12).upper()
    return "-".join(raw[index : index + 6] for index in range(0, len(raw), 6))


def normalize_site_id(value: str) -> str:
    lowered = value.strip().lower()
    cleaned: list[str] = []
    previous_separator = False

    for character in lowered:
        allowed = character.isalnum() or character in {"_", "-"}
        if allowed:
            cleaned.append(character)
            previous_separator = False
            continue
        if not previous_separator:
            cleaned.append("-")
            previous_separator = True

    collapsed = "".join(cleaned).strip("-_")
    if not collapsed:
        raise ValueError("site_id must contain at least one alphanumeric character")
    if len(collapsed) < 2:
        collapsed = f"{collapsed}0"
    if len(collapsed) > 64:
        collapsed = collapsed[:64].rstrip("-_")
    if not collapsed[0].isalnum():
        raise ValueError("site_id must start with a letter or number")
    for character in collapsed:
        if not (character.isalnum() or character in {"_", "-"}):
            raise ValueError("site_id must use lowercase letters, numbers, hyphens, or underscores")
    return collapsed


def generate_site_id(prefix: str = "site") -> str:
    normalized_prefix = normalize_site_id(prefix)
    suffix = secrets.token_hex(4)
    site_id = f"{normalized_prefix}-{suffix}"
    return site_id[:64]


def derive_site_password(secret: str, site_id: str, credential_version: int) -> str:
    if credential_version < 1:
        raise ValueError("credential_version must be at least 1")
    normalized_site_id = normalize_site_id(site_id)
    message = f"{normalized_site_id}:{credential_version}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
