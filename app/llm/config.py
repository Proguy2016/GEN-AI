"""LLM configuration model (same idea as Lab 8's llm/config.py)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LLMConfig(BaseModel):
    """Settings for one LLM provider. Secrets are passed separately, never logged."""

    provider: str = Field(default="gemini", description="Which provider client to use")
    model_name: str = Field(default="gemini-3.5-flash-lite", description="Model ID sent to the provider")
    temperature: float = Field(
        default=0.2, ge=0.0, le=2.0,
        description="Low temperature = more repeatable test designs",
    )
    max_tokens: int = Field(default=4096, gt=0, description="Upper limit on generated tokens")
    timeout_sec: float = Field(default=60.0, gt=0, description="HTTP timeout for one call")
