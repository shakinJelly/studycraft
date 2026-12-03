"""Generic authenticated site reader.

Lets the agent read pages from user-connected sites (e.g. Piazza) that require
authentication. Each site is configured from the WebUI under
``tools.integrations.custom_sites`` with a base URL and an auth secret
(cookie / bearer token / custom header). This tool fetches a URL on a connected
site's domain — injecting the stored auth — and returns readable text so the
agent can browse and analyze the content the same way it does Canvas pages.

SSRF protection is inherited from the shared web helpers: every request and
redirect hop is validated against ``nanobot.security.network`` before it is made.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

import httpx
from loguru import logger

from nanobot.agent.tools.base import Tool, tool_parameters
from nanobot.agent.tools.schema import StringSchema, tool_parameters_schema
from nanobot.agent.tools.web import (
    _DEFAULT_USER_AGENT,
    _UNTRUSTED_BANNER,
    _get_with_safe_redirects,
    _normalize,
    _strip_tags,
    _validate_url_safe,
)
from nanobot.webui.personal_runtime import personal_integration

_MAX_CHARS = 50_000


class _SiteEntry:
    """A resolved snapshot of one configured custom site."""

    __slots__ = ("name", "base_url", "auth_kind", "auth_value")

    def __init__(self, name: str, base_url: str, auth_kind: str, auth_value: str) -> None:
        self.name = name
        self.base_url = base_url
        self.auth_kind = auth_kind
        self.auth_value = auth_value


def _sites_from_ctx(ctx: Any) -> list[Any]:
    try:
        return list(ctx.config.integrations.custom_sites)
    except AttributeError:
        return []


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().lstrip(".")


def _host_matches(target_url: str, site_base_url: str) -> bool:
    """True when the target host equals, or is a subdomain of, the site host.

    Uses a dot-boundary check so ``evilpiazza.com`` does not match ``piazza.com``.
    """
    target = _host(target_url)
    site = _host(site_base_url)
    if not target or not site:
        return False
    return target == site or target.endswith("." + site)


def _auth_headers(site: Any) -> dict[str, str]:
    kind = getattr(site, "auth_kind", "cookie")
    value = (getattr(site, "auth_value", "") or "").strip()
    if not value:
        return {}
    if kind == "cookie":
        return {"Cookie": value}
    if kind == "bearer":
        return {"Authorization": f"Bearer {value}"}
    if kind == "header":
        name, sep, header_value = value.partition(":")
        name = name.strip()
        if name and sep:
            return {name: header_value.strip()}
        return {}
    return {}


@tool_parameters(
    tool_parameters_schema(
        url=StringSchema(
            "Full URL on a connected site's domain, e.g. "
            "https://piazza.com/class/xxxx/post/123",
        ),
        required=["url"],
    )
)
class CustomSiteReadTool(Tool):
    """Fetch a page from a user-connected authenticated site and return its text."""

    _scopes = {"core", "subagent"}

    def __init__(self, sites: list[Any], *, proxy: str | None = None, user_agent: str | None = None) -> None:
        self._sites = sites
        self._proxy = proxy
        self._user_agent = user_agent or _DEFAULT_USER_AGENT

    @classmethod
    def enabled(cls, ctx: Any) -> bool:
        return bool(getattr(ctx, "personal_runtime", False)) or len(_sites_from_ctx(ctx)) >= 1

    @classmethod
    def create(cls, ctx: Any) -> Tool:
        proxy: str | None = None
        user_agent: str | None = None
        try:
            web = ctx.config.web
            proxy = web.proxy
            user_agent = web.user_agent
        except AttributeError:
            pass
        raw_sites = _sites_from_ctx(ctx)
        sites: list[Any] = []
        for site in raw_sites:
            auth_value = getattr(site, "auth_value", "") or ""
            # Best-effort ${VAR} expansion; fall back to the literal value.
            if "${" in auth_value:
                try:
                    from nanobot.config.loader import _resolve_env_vars

                    auth_value = str(_resolve_env_vars(auth_value))
                except Exception:
                    pass
            sites.append(
                _SiteEntry(
                    name=getattr(site, "name", ""),
                    base_url=getattr(site, "base_url", ""),
                    auth_kind=getattr(site, "auth_kind", "cookie"),
                    auth_value=auth_value,
                )
            )
        return cls(sites, proxy=proxy, user_agent=user_agent)

    @property
    def name(self) -> str:
        return "custom_site_read"

    @property
    def description(self) -> str:
        names = ", ".join(site.name for site in self._sites_for_request()) or "none"
        return (
            "Fetch a page from one of the user's connected authenticated sites and "
            "return its readable text (HTML → text). Use this to read and analyze "
            "pages that require login, such as course forums. Pass a full URL on a "
            f"connected site's domain. Connected sites: {names}."
        )

    @property
    def read_only(self) -> bool:
        return True

    def _sites_for_request(self) -> list[Any]:
        personal, section = personal_integration("custom_sites")
        if not personal:
            return self._sites
        if not isinstance(section, list):
            return []
        return [
            _SiteEntry(
                name=str(row.get("name") or ""),
                base_url=str(row.get("base_url") or ""),
                auth_kind=str(row.get("auth_kind") or "cookie"),
                auth_value=str(row.get("auth_value") or ""),
            )
            for row in section
            if isinstance(row, dict)
        ]

    def _match_site(self, url: str) -> Any | None:
        return next(
            (site for site in self._sites_for_request() if _host_matches(url, site.base_url)),
            None,
        )

    async def execute(self, url: str, **kwargs: Any) -> Any:
        url = (url or "").strip(" \t\r\n`\"'")
        site = self._match_site(url)
        if site is None:
            allowed = ", ".join(
                sorted({_host(s.base_url) for s in self._sites_for_request() if _host(s.base_url)})
            )
            return json.dumps(
                {
                    "error": "URL host is not a connected site",
                    "url": url,
                    "allowed_hosts": allowed,
                    "hint": "Connect this site in Settings → Integrations first.",
                },
                ensure_ascii=False,
            )

        is_valid, error_msg = _validate_url_safe(url)
        if not is_valid:
            return json.dumps(
                {"error": f"URL validation failed: {error_msg}", "url": url},
                ensure_ascii=False,
            )

        headers = {"User-Agent": self._user_agent, **_auth_headers(site)}
        try:
            async with httpx.AsyncClient(proxy=self._proxy, timeout=30.0) as client:
                r, redirect_error = await _get_with_safe_redirects(client, url, headers=headers)
                if redirect_error:
                    return json.dumps({"error": redirect_error, "url": url}, ensure_ascii=False)
                if r is None:
                    return json.dumps({"error": "Fetch failed", "url": url}, ensure_ascii=False)
                r.raise_for_status()
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            hint = (
                "The stored credential may be missing or expired — reconnect the site."
                if status in (401, 403)
                else None
            )
            return json.dumps(
                {"error": f"HTTP {status}", "url": url, "site": site.name, "hint": hint},
                ensure_ascii=False,
            )
        except Exception as e:  # pragma: no cover - network failure paths
            logger.exception("custom_site_read error for {}", url)
            return json.dumps({"error": str(e), "url": url}, ensure_ascii=False)

        ctype = r.headers.get("content-type", "")
        if "application/json" in ctype:
            try:
                text, extractor = json.dumps(r.json(), indent=2, ensure_ascii=False), "json"
            except Exception:
                text, extractor = r.text, "raw"
        elif "text/html" in ctype or r.text[:256].lower().startswith(("<!doctype", "<html")):
            text, extractor = _extract_html(r.text)
        else:
            text, extractor = r.text, "raw"

        truncated = len(text) > _MAX_CHARS
        if truncated:
            text = text[:_MAX_CHARS]
        text = f"{_UNTRUSTED_BANNER}\n\n{text}"
        return json.dumps(
            {
                "url": url,
                "site": site.name,
                "status": r.status_code,
                "extractor": extractor,
                "truncated": truncated,
                "untrusted": True,
                "text": text,
            },
            ensure_ascii=False,
        )


def _extract_html(html_text: str) -> tuple[str, str]:
    """Extract readable text from HTML, preferring readability-lxml."""
    try:
        from readability import Document

        doc = Document(html_text)
        content = _normalize(_strip_tags(doc.summary()))
        title = doc.title()
        if title:
            content = f"# {title}\n\n{content}"
        return content, "readability"
    except Exception:
        return _normalize(_strip_tags(html_text)), "html"
