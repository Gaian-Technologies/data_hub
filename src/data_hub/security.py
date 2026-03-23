from __future__ import annotations

import hashlib
import secrets


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def generate_password() -> str:
    return secrets.token_urlsafe(32)


def generate_invite_code() -> str:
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
