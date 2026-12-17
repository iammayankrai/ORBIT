import json
from abc import ABC, abstractmethod
from typing import Any


class AIProvider(ABC):
    """AIService talks to this interface only. Swapping providers (Gemini,
    OpenAI, a local model, ...) never requires touching route or service
    code — just point AIService at a different AIProvider implementation."""

    @abstractmethod
    def explain(self, *, intent: str, question: str, context: dict[str, Any]) -> str:
        """Return a short natural-language explanation of `context`'s
        numbers, in answer to `question`. Must not invent numbers that
        aren't in `context` — the provider explains, it doesn't compute."""
        raise NotImplementedError


class ProviderError(Exception):
    """A provider could not produce an answer (timeout, quota, refusal,
    empty reply). Raised only in strict mode - see each provider."""


PROMPT_TEMPLATE = """You are a business intelligence analyst. Answer the user's question using ONLY the
numbers in the JSON data below — never invent, estimate, or round differently than what's given.
Respond in 1-3 short sentences, plain business language, no markdown, no preamble.

Question: {question}

Data:
{data}
"""


def build_prompt(question: str, context: dict[str, Any]) -> str:
    """The one prompt every model gets, so answers differ only by model."""
    return PROMPT_TEMPLATE.format(question=question, data=json.dumps(context, default=str))
