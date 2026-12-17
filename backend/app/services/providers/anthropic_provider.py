from typing import Any

import anthropic

from app.config import settings
from app.services.providers.base import AIProvider, ProviderError, build_prompt


class AnthropicProvider(AIProvider):
    """Phrases an explanation with a Claude model. Used by the model arena,
    so it is always strict: any failure raises ProviderError rather than
    substituting another answer.

    The request carries only what every Claude model accepts (no sampling
    or thinking settings), so any model id works. Refusal fallbacks are
    deliberately not enabled: a fallback would answer with a different
    model, and the arena would credit the wrong contestant.
    """

    def __init__(self, model: str) -> None:
        self._model = model
        # Zero-arg client: ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an
        # `ant auth login` profile.
        self._client = anthropic.Anthropic(timeout=float(settings.AI_REQUEST_TIMEOUT_SECONDS), max_retries=1)

    def explain(self, *, intent: str, question: str, context: dict[str, Any]) -> str:
        try:
            response = self._client.messages.create(
                model=self._model,
                # Room for the model's thinking as well as a 1-3 sentence answer.
                max_tokens=4096,
                messages=[{"role": "user", "content": build_prompt(question, context)}],
            )
        except anthropic.RateLimitError as exc:
            raise ProviderError("Claude: rate limited") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Claude: HTTP {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Claude: could not connect") from exc

        if response.stop_reason == "refusal":
            raise ProviderError("Claude: declined to answer")
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if not text:
            raise ProviderError("Claude: empty response")
        return text[: settings.AI_MAX_RESPONSE_LENGTH]
