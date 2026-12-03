"""Discovery for the two supported interaction channels."""
from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nanobot.channels.base import BaseChannel

SUPPORTED_CHANNELS = ("websocket", "feishu")


def discover_channel_names() -> list[str]:
    """Return the fixed built-in channel allowlist."""
    return list(SUPPORTED_CHANNELS)


def load_channel_class(module_name: str) -> type[BaseChannel]:
    """Import *module_name* and return the first BaseChannel subclass found."""
    from nanobot.channels.base import BaseChannel as _Base

    mod = importlib.import_module(f"nanobot.channels.{module_name}")
    for attr in dir(mod):
        obj = getattr(mod, attr)
        if isinstance(obj, type) and issubclass(obj, _Base) and obj is not _Base:
            return obj
    raise ImportError(f"No BaseChannel subclass in nanobot.channels.{module_name}")


def discover_enabled(
    enabled_names: set[str],
    *,
    _names: list[str] | None = None,
) -> dict[str, type[BaseChannel]]:
    """Return supported channels whose names are enabled."""
    names = _names if _names is not None else discover_channel_names()
    result: dict[str, type[BaseChannel]] = {}
    for modname in names:
        if modname not in enabled_names:
            continue
        try:
            result[modname] = load_channel_class(modname)
        except ImportError:
            continue

    return result


def discover_all() -> dict[str, type[BaseChannel]]:
    """Return both supported channels."""
    names = discover_channel_names()
    return discover_enabled(set(names), _names=names)
