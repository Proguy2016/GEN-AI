"""Abstract LLM client (same idea as Lab 8's llm/base.py).

Every provider client takes a list of chat messages and returns an LLMResponse that
carries the text plus the numbers we must show the tester: tokens and response time.

messages format:
[
    {"role": "system", "content": "You are ..."},
    {"role": "user", "content": "..."},
]
"""

from __future__ import annotations

import json
import math
import re
from abc import ABC, abstractmethod
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.config import LLMConfig


class LLMClientError(RuntimeError):
    """Raised when the model call fails or the reply cannot be used."""


class LLMResponse(BaseModel):
    """Text returned by the model plus timing and token usage for that one call."""

    text: str
    configured_model: str
    model_version: str
    prompt_tokens: int
    output_tokens: int
    total_tokens: int
    token_source: Literal["provider", "estimated"]
    model_response_ms: int


def estimate_tokens(text: str) -> int:
    """Rough token estimate (about 4 characters per token). Always labelled 'estimated'."""
    return max(1, math.ceil(len(text) / 4))


def strip_json_fences(raw_text: str) -> str:
    """Remove ```json ... ``` fences that some models put around JSON."""
    text = raw_text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else text


ModelT = TypeVar("ModelT", bound=BaseModel)


class LLMClient(ABC):
    """Base class for all providers. Subclasses implement generate()."""

    def __init__(self, config: LLMConfig):
        self.config = config

    @abstractmethod
    def generate(self, messages: list[dict[str, str]]) -> LLMResponse:
        """Send the messages to the model and return the full reply."""
        raise NotImplementedError

    def generate_json(
        self, messages: list[dict[str, str]], output_model: type[ModelT]
    ) -> tuple[ModelT, LLMResponse]:
        """Call the model and validate its JSON reply with a Pydantic model.

        Validation is how we refuse malformed or off-schema model output instead of
        passing it further down the workflow.
        """
        response = self.generate(messages)
        try:
            data = json.loads(strip_json_fences(response.text))
            parsed = output_model.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMClientError(
                f"The model reply did not match the expected JSON structure: {exc}"
            ) from exc
        return parsed, response
