"""The one place that knows which AI providers exist, whether each is
configured, and how to construct it. Ask AI (`ai_service`) and the model
arena (`arena`) both go through here, so adding a provider means adding it
to this module and nowhere else.

Provider SDKs are imported only when a provider is created, so none of them
is needed unless it is used.
"""

from __future__ import annotations

import os

from app.config import settings
from app.services.providers.base import AIProvider

TEMPLATE = "template"  # Orbit's own fill-in-the-blanks answer: no model, no key
MODEL_PROVIDERS = ("gemini", "anthropic", "openai")


def is_configured(provider: str) -> bool:
    """Whether `provider` has what it needs to be called."""
    if provider == TEMPLATE:
        return True
    if provider == "gemini":
        return bool(settings.GEMINI_API_KEY)
    if provider == "anthropic":
        return bool(settings.ANTHROPIC_API_KEY or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    if provider == "openai":
        # An OpenAI-compatible server may be a local one that needs no key.
        return bool(settings.OPENAI_API_KEY) or "api.openai.com" not in settings.OPENAI_BASE_URL
    return False


def create(provider: str, model: str | None = None, *, strict: bool = True) -> AIProvider:
    """A provider instance for `model`.

    `strict` providers raise ProviderError when they cannot answer; that is
    what the arena needs (a substitute answer must never be scored as the
    model's) and what `ai_service` catches to fall back to the template.
    Only Gemini has a non-strict mode, which falls back by itself.
    """
    if provider == TEMPLATE:
        from app.services.providers.demo_provider import DemoProvider

        return DemoProvider()
    if provider == "gemini":
        from app.services.providers.gemini_provider import GeminiProvider

        return GeminiProvider(model=model or None, strict=strict)
    if provider == "anthropic":
        from app.services.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(model)
    if provider == "openai":
        from app.services.providers.openai_compatible_provider import OpenAICompatibleProvider

        return OpenAICompatibleProvider(model)
    raise ValueError(f"Unknown AI provider: {provider!r}")


def live() -> tuple[str, str | None] | None:
    """(provider, model) that Ask AI uses in live mode, or None when live
    mode is off or its provider is not usable - Ask AI then answers from the
    template. Gemini has a default model (GEMINI_MODEL); the others need
    AI_MODEL."""
    if settings.AI_MODE.lower() != "live":
        return None
    provider = settings.AI_PROVIDER.lower()
    if provider not in MODEL_PROVIDERS or not is_configured(provider):
        return None
    model = settings.AI_MODEL or (settings.GEMINI_MODEL if provider == "gemini" else "")
    return (provider, model) if model else None
