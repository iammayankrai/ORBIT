from typing import Any

import httpx

from app.config import settings
from app.services.providers.base import AIProvider, ProviderError, build_prompt


class OpenAICompatibleProvider(AIProvider):
    """Phrases an explanation through any server that speaks the OpenAI chat
    completions protocol (OpenAI itself, OpenRouter, Groq, a local Ollama...),
    selected by OPENAI_BASE_URL. Used by the model arena, so always strict.

    Only `model` and `messages` are sent: token-limit and sampling parameter
    names differ between these servers, and the reply is short anyway.
    """

    def __init__(self, model: str) -> None:
        self._model = model
        self._url = settings.OPENAI_BASE_URL.rstrip("/") + "/chat/completions"

    def explain(self, *, intent: str, question: str, context: dict[str, Any]) -> str:
        headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}"} if settings.OPENAI_API_KEY else {}
        body = {"model": self._model, "messages": [{"role": "user", "content": build_prompt(question, context)}]}
        try:
            res = httpx.post(self._url, json=body, headers=headers, timeout=settings.AI_REQUEST_TIMEOUT_SECONDS)
            res.raise_for_status()
            text = (res.json()["choices"][0]["message"]["content"] or "").strip()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"{self._model}: HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self._model}: could not connect") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError(f"{self._model}: unexpected response") from exc
        if not text:
            raise ProviderError(f"{self._model}: empty response")
        return text[: settings.AI_MAX_RESPONSE_LENGTH]
