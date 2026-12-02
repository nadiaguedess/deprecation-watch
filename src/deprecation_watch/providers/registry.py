"""Central registry of provider adapters.

Adding a provider = one new file in this package + one line in ``_FACTORIES`` below
(+ an offline fixture, a test, a row in docs/SOURCES.md and in the README).
"""

from __future__ import annotations

from collections.abc import Callable

from .anthropic import AnthropicAdapter
from .base import ProviderAdapter
from .google import GoogleAdapter
from .openai import OpenAIAdapter
from .xai import XAIAdapter

_FACTORIES: dict[str, Callable[[], ProviderAdapter]] = {
    "openai": OpenAIAdapter,
    "anthropic": AnthropicAdapter,
    "google": GoogleAdapter,
    "xai": XAIAdapter,
}


def provider_ids() -> list[str]:
    return list(_FACTORIES)


def get_adapter(provider_id: str) -> ProviderAdapter:
    try:
        return _FACTORIES[provider_id]()
    except KeyError:
        raise KeyError(f"unknown provider: {provider_id}") from None


def all_adapters() -> list[ProviderAdapter]:
    return [f() for f in _FACTORIES.values()]
