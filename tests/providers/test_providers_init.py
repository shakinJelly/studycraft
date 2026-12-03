"""The provider package exposes only the DeepSeek-compatible implementation."""

from nanobot.config.schema import Config
from nanobot.providers import LLMProvider, LLMResponse, OpenAICompatProvider
from nanobot.providers.factory import UnconfiguredDeepSeekProvider, make_provider
from nanobot.providers.registry import PROVIDERS


def test_provider_exports_are_trimmed() -> None:
    assert LLMProvider is not None
    assert LLMResponse is not None
    assert OpenAICompatProvider is not None
    assert [provider.name for provider in PROVIDERS] == ["deepseek"]


def test_unconfigured_deepseek_provider_can_start_gateway_runtime() -> None:
    provider = make_provider(Config())

    assert isinstance(provider, UnconfiguredDeepSeekProvider)
    assert provider.get_default_model() == "deepseek-chat"
