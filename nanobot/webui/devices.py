"""Browser-device identities and ownership helpers for the WebUI gateway.

Device credentials are deliberately separate from short-lived gateway tokens.
Only a SHA-256 digest is persisted; the bearer credential is returned once at
enrolment and is expected to live in the browser's local storage.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from calendar import timegm
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from nanobot.config.paths import get_webui_dir

DEVICE_REGISTRY_SCHEMA_VERSION = 1
LEGACY_OWNER_ID = "legacy-owner"
_DEVICE_ID_RE = re.compile(r"^dev_[A-Za-z0-9_-]{12,32}$")
_MAX_REGISTRY_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class DevicePrincipal:
    """Authenticated gateway principal carried by scoped access tokens."""

    id: str
    role: Literal["admin", "user"] = "user"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


LEGACY_ADMIN = DevicePrincipal(LEGACY_OWNER_ID, "admin")


def is_valid_device_id(value: Any) -> bool:
    """Return whether *value* is a canonical ordinary-device principal ID."""

    return isinstance(value, str) and _DEVICE_ID_RE.fullmatch(value) is not None


def device_registry_path() -> Path:
    return get_webui_dir() / "devices.json"


def owner_for_chat_id(chat_id: str) -> str:
    """Return the owner encoded in a WebUI chat id.

    Pre-isolation UUIDs and named legacy sessions intentionally map to the
    legacy administrator. New device chats use ``dev_xxx:<uuid>``.
    """

    prefix, separator, _rest = str(chat_id).partition(":")
    if separator and (is_valid_device_id(prefix) or prefix == LEGACY_OWNER_ID):
        return prefix
    return LEGACY_OWNER_ID


def principal_can_access_chat(principal: DevicePrincipal, chat_id: str) -> bool:
    return principal.is_admin or owner_for_chat_id(chat_id) == principal.id


def new_scoped_chat_id(principal: DevicePrincipal) -> str:
    return f"{principal.id}:{uuid.uuid4()}"


class DeviceRegistry:
    """Small, atomic registry of persistent browser-device credentials."""

    def __init__(self, path: Path | None = None, *, max_devices: int = 1_000) -> None:
        self.path = path or device_registry_path()
        self.max_devices = max(1, max_devices)
        self._records: dict[str, dict[str, Any]] = {}
        self._loaded = False

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self.path.is_file():
            return
        try:
            if self.path.stat().st_size > _MAX_REGISTRY_BYTES:
                return
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        rows = raw.get("devices") if isinstance(raw, dict) else None
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            device_id = row.get("id")
            digest = row.get("token_hash")
            if not is_valid_device_id(device_id):
                continue
            if not isinstance(digest, str) or len(digest) != 64:
                continue
            self._records[device_id] = {
                "id": device_id,
                "token_hash": digest,
                "created_at": row.get("created_at"),
                "last_seen_at": row.get("last_seen_at"),
            }

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": DEVICE_REGISTRY_SCHEMA_VERSION,
            "devices": sorted(self._records.values(), key=lambda row: str(row["id"])),
        }
        encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb", closefd=False) as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            os.close(fd)
        os.replace(tmp, self.path)
        try:
            dir_fd = os.open(self.path.parent, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    def enroll(self) -> tuple[DevicePrincipal, str]:
        """Create a user device and return its one-time plaintext credential."""

        self._load()
        if len(self._records) >= self.max_devices:
            raise RuntimeError("device registry is full")
        while True:
            device_id = f"dev_{secrets.token_urlsafe(12)}"
            if device_id not in self._records:
                break
        token = f"nbdv_{secrets.token_urlsafe(32)}"
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._records[device_id] = {
            "id": device_id,
            "token_hash": self._digest(token),
            "created_at": now,
            "last_seen_at": now,
        }
        self._save()
        return DevicePrincipal(device_id, "user"), token

    def authenticate(self, token: str | None) -> DevicePrincipal | None:
        if not isinstance(token, str) or not token.startswith("nbdv_"):
            return None
        self._load()
        digest = self._digest(token)
        matched: dict[str, Any] | None = None
        for row in self._records.values():
            stored = row.get("token_hash")
            if isinstance(stored, str) and hmac.compare_digest(stored, digest):
                matched = row
                break
        if matched is None:
            return None
        # Last-seen is operational metadata only; avoid a disk write on every
        # token refresh by updating at most once per hour.
        now_epoch = time.time()
        previous = matched.get("last_seen_at")
        should_write = True
        if isinstance(previous, str):
            try:
                previous_epoch = timegm(time.strptime(previous, "%Y-%m-%dT%H:%M:%SZ"))
                should_write = now_epoch - previous_epoch >= 3_600
            except ValueError:
                pass
        if should_write:
            matched["last_seen_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self._save()
        return DevicePrincipal(str(matched["id"]), "user")
