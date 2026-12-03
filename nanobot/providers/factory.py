"""Create the DeepSeek chat provider."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nanobot.config.schema import Config, ModelPresetConfig
from nanobot.providers.base import LLMProvider, LLMResponse
from nanobot.providers.registry import find_by_name


@dataclass(frozen=True)
class ProviderSnapshot:
    provider: LLMProvider
    model: str
    context_window_tokens: int
    signature: tuple[object, ...]


class UnconfiguredDeepSeekProvider(LLMProvider):
    """Settings-only provider used until a DeepSeek credential is saved."""

    def get_default_model(self) -> str:
        return "deepseek-chat"

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> LLMResponse:
        return LLMResponse(
            content="DeepSeek 尚未配置。请先在 WebUI 设置中填写 API Key。",
            finish_reason="stop",
        )


def _resolve_model_preset(
    config: Config,
    *,
    preset_name: str | None = None,
    preset: ModelPresetConfig | None = None,
) -> ModelPresetConfig:
    return preset if preset is not None else config.resolve_preset(preset_name)


def make_provider(
    config: Config,
    *,
    preset_name: str | None = None,
    preset: ModelPresetConfig | None = None,
    model: str | None = None,
) -> LLMProvider:
    """Create DeepSeek, or a settings-only placeholder when no key exists."""
    resolved = _resolve_model_preset(config, preset_name=preset_name, preset=preset)
    provider_config = config.providers.deepseek
    if not provider_config.api_key:
        provider: LLMProvider = UnconfiguredDeepSeekProvider()
    else:
        from nanobot.providers.openai_compat_provider import OpenAICompatProvider

        provider = OpenAICompatProvider(
            api_key=provider_config.api_key,
            api_base=provider_config.api_base or "https://api.deepseek.com",
            default_model=model or resolved.model,
            extra_headers=provider_config.extra_headers,
            spec=find_by_name("deepseek"),
            extra_body=provider_config.extra_body,
            extra_query=provider_config.extra_query,
        )
    provider.generation = resolved.to_generation_settings()
    return provider


def provider_signature(
    config: Config,
    *,
    preset_name: str | None = None,
    preset: ModelPresetConfig | None = None,
) -> tuple[object, ...]:
    resolved = _resolve_model_preset(config, preset_name=preset_name, preset=preset)
    p = config.providers.deepseek
    return (
        resolved.model,
        "deepseek",
        p.api_key,
        p.api_base,
        p.extra_headers,
        p.extra_body,
        p.extra_query,
        resolved.max_tokens,
        resolved.temperature,
        resolved.reasoning_effort,
        resolved.context_window_tokens,
    )


def build_provider_snapshot(
    config: Config,
    *,
    preset_name: str | None = None,
    preset: ModelPresetConfig | None = None,
) -> ProviderSnapshot:
    resolved = _resolve_model_preset(config, preset_name=preset_name, preset=preset)
    return ProviderSnapshot(
        provider=make_provider(config, preset=resolved),
        model=resolved.model,
        context_window_tokens=resolved.context_window_tokens,
        signature=provider_signature(config, preset=resolved),
    )


def load_provider_snapshot(
    config_path: Path | None = None,
    *,
    preset_name: str | None = None,
) -> ProviderSnapshot:
    from nanobot.config.loader import load_config, resolve_config_env_vars

    return build_provider_snapshot(
        resolve_config_env_vars(load_config(config_path)),
        preset_name=preset_name,
    )
