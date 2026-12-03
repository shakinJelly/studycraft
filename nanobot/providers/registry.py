"""DeepSeek provider metadata.

The trimmed product exposes one chat provider.  Keeping the small registry
contract lets the rest of the runtime and WebUI share the same metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    keywords: tuple[str, ...]
    env_key: str
    display_name: str
    backend: str = "openai_compat"
    env_extras: tuple[tuple[str, str], ...] = ()
    is_gateway: bool = False
    is_local: bool = False
    detect_by_key_prefix: str = ""
    detect_by_base_keyword: str = ""
    default_api_base: str = ""
    strip_model_prefix: bool = False
    supports_max_completion_tokens: bool = False
    model_overrides: tuple[tuple[str, dict[str, Any]], ...] = ()
    is_oauth: bool = False
    is_direct: bool = False
    is_transcription_only: bool = False
    supports_prompt_caching: bool = False
    thinking_style: str = "thinking_type"
    gateway_reasoning_style: str = ""
    reasoning_as_content: bool = False

    @property
    def label(self) -> str:
        return self.display_name


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        name="deepseek",
        keywords=("deepseek",),
        env_key="DEEPSEEK_API_KEY",
        display_name="DeepSeek",
        default_api_base="https://api.deepseek.com",
        thinking_style="thinking_type",
    ),
)


def find_by_name(name: str) -> ProviderSpec | None:
    normalized = name.replace("-", "_").lower()
    return next((spec for spec in PROVIDERS if spec.name == normalized), None)
