"""Token state for the embedded WebUI gateway."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from websockets.http11 import Request as WsRequest

from nanobot.webui.devices import LEGACY_ADMIN, DevicePrincipal
from nanobot.webui.http_utils import bearer_token, parse_query, query_first


@dataclass(frozen=True, slots=True)
class GatewayGrant:
    """A short-lived token grant bound to one authenticated principal."""

    principal: DevicePrincipal
    expires_at: float


@dataclass
class GatewayTokenStore:
    """Own short-lived WebSocket and WebUI API tokens for one gateway process."""

    max_tokens: int = 10_000
    # Float values remain accepted for compatibility with older embedders and
    # focused tests that seed the stores directly.
    issued_tokens: dict[str, GatewayGrant | float] = field(default_factory=dict)
    api_tokens: dict[str, GatewayGrant | float] = field(default_factory=dict)

    @staticmethod
    def _as_grant(value: GatewayGrant | float | None) -> GatewayGrant | None:
        if isinstance(value, GatewayGrant):
            return value
        if isinstance(value, int | float):
            return GatewayGrant(LEGACY_ADMIN, float(value))
        return None

    def api_grant(self, request: WsRequest) -> GatewayGrant | None:
        """Return the request's scoped API grant, if it is still valid."""

        self._purge_expired_api_tokens()
        token = bearer_token(request.headers) or query_first(
            parse_query(request.path), "token"
        )
        if not token:
            return None
        grant = self._as_grant(self.api_tokens.get(token))
        if grant is None or time.monotonic() > grant.expires_at:
            self.api_tokens.pop(token, None)
            return None
        return grant

    def check_api_token(self, request: WsRequest) -> bool:
        return self.api_grant(request) is not None

    def can_issue(self, *, include_api_token: bool = False) -> bool:
        self._purge_expired_issued_tokens()
        self._purge_expired_api_tokens()
        if len(self.issued_tokens) >= self.max_tokens:
            return False
        if include_api_token and len(self.api_tokens) >= self.max_tokens:
            return False
        return True

    def issue_token(
        self,
        ttl_s: int | float,
        *,
        api_token: bool = False,
        principal: DevicePrincipal = LEGACY_ADMIN,
    ) -> str:
        token_value = f"nbwt_{secrets.token_urlsafe(32)}"
        expiry = time.monotonic() + float(ttl_s)
        grant = GatewayGrant(principal=principal, expires_at=expiry)
        self.issued_tokens[token_value] = grant
        if api_token:
            self.api_tokens[token_value] = grant
        return token_value

    def take_issued_grant_if_valid(self, token_value: str | None) -> GatewayGrant | None:
        if not token_value:
            return None
        self._purge_expired_issued_tokens()
        grant = self._as_grant(self.issued_tokens.pop(token_value, None))
        if grant is None or time.monotonic() > grant.expires_at:
            return None
        return grant

    def take_issued_token_if_valid(self, token_value: str | None) -> bool:
        return self.take_issued_grant_if_valid(token_value) is not None

    def clear(self) -> None:
        self.issued_tokens.clear()
        self.api_tokens.clear()

    def _purge_expired_api_tokens(self) -> None:
        now = time.monotonic()
        for token_key, value in list(self.api_tokens.items()):
            grant = self._as_grant(value)
            if grant is None or now > grant.expires_at:
                self.api_tokens.pop(token_key, None)

    def _purge_expired_issued_tokens(self) -> None:
        now = time.monotonic()
        for token_key, value in list(self.issued_tokens.items()):
            grant = self._as_grant(value)
            if grant is None or now > grant.expires_at:
                self.issued_tokens.pop(token_key, None)


def token_response_payload(token: str, expires_in: Any) -> dict[str, Any]:
    return {"token": token, "expires_in": expires_in}
