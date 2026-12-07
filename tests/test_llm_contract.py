"""Contract tests for LLM provider validation and error handling."""

from __future__ import annotations

import pytest

from devx.config import Settings
from devx.llm import (
    ModelConfigurationError,
    create_llm,
    get_provider,
)


def test_get_provider_unknown_raises_configuration_error():
    with pytest.raises(ModelConfigurationError) as exc_info:
        get_provider("not-a-real-provider")
    assert "Unknown provider" in str(exc_info.value)


@pytest.mark.parametrize(
    "provider",
    ["openai", "openrouter", "anthropic", "gemini", "baseten"],
)
def test_provider_missing_api_key_raises_configuration_error(provider: str):
    """Providers that require an API key should reject placeholder/empty keys."""
    settings = Settings(
        provider=provider,
        model="test-model",
        api_key="sk-placeholder",
        base_url="http://localhost:1234/v1" if provider in {"openrouter", "baseten", "ollama"} else "http://localhost:4000/v1",
    )
    # Ollama allows placeholder api key in practice? Let us check: OllamaProvider.validate_settings only checks base_url.
    if provider == "ollama":
        pytest.skip("Ollama does not require a real API key in validate_settings")
    with pytest.raises(ModelConfigurationError):
        create_llm(settings)


def test_ollama_missing_base_url_raises_configuration_error():
    settings = Settings(
        provider="ollama",
        model="llama3",
        api_key="",
        base_url="",
    )
    with pytest.raises(ModelConfigurationError) as exc_info:
        create_llm(settings)
    assert "base url" in str(exc_info.value).lower()


def test_openrouter_missing_base_url_raises_configuration_error():
    settings = Settings(
        provider="openrouter",
        model="openrouter/free",
        api_key="sk-or-v1-test",
        base_url="",
    )
    with pytest.raises(ModelConfigurationError) as exc_info:
        create_llm(settings)
    assert "base url" in str(exc_info.value).lower()


def test_baseten_missing_base_url_raises_configuration_error():
    settings = Settings(
        provider="baseten",
        model="some-model",
        api_key="sk-baseten-test",
        base_url="",
    )
    with pytest.raises(ModelConfigurationError) as exc_info:
        create_llm(settings)
    assert "base url" in str(exc_info.value).lower()


def test_google_alias_resolves_to_gemini_provider():
    provider = get_provider("google")
    assert provider.name == "gemini"
