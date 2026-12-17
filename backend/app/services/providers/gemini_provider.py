from typing import Any

import google.generativeai as genai

from app.config import settings
from app.services.providers.base import AIProvider, ProviderError, build_prompt
from app.services.providers.demo_provider import DemoProvider


class GeminiProvider(AIProvider):
    """Calls the Gemini API to phrase an explanation of numbers `ai_service`
    already computed.

    By default it falls back to DemoProvider's deterministic template on any
    failure (timeout, quota, network) so a live-mode outage never breaks Ask
    AI. With `strict=True` (the model arena) it raises ProviderError instead:
    a template answer must never be scored as this model's."""

    def __init__(self, model: str | None = None, strict: bool = False) -> None:
        genai.configure(api_key=settings.GEMINI_API_KEY)
        self._model = genai.GenerativeModel(model or settings.GEMINI_MODEL)
        self._strict = strict
        self._fallback = DemoProvider()

    def explain(self, *, intent: str, question: str, context: dict[str, Any]) -> str:
        try:
            response = self._model.generate_content(
                build_prompt(question, context),
                generation_config=genai.GenerationConfig(
                    max_output_tokens=200,
                    temperature=0.3,
                ),
                request_options={"timeout": settings.AI_REQUEST_TIMEOUT_SECONDS},
            )
            text = (response.text or "").strip()
            if not text:
                raise ValueError("empty response from Gemini")
            return text[: settings.AI_MAX_RESPONSE_LENGTH]
        except Exception as exc:
            if self._strict:
                raise ProviderError(f"Gemini: {type(exc).__name__}") from exc
            return self._fallback.explain(intent=intent, question=question, context=context)
