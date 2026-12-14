"""Google Gemini free-tier client over plain REST (httpx).

Same role as Lab 8's groq_client.py: turn chat messages into one provider request.
The API key travels only in the x-goog-api-key header; it is never logged or returned.
"""

from __future__ import annotations

import time

import httpx

from app.llm.base import LLMClient, LLMClientError, LLMResponse, estimate_tokens
from app.llm.config import LLMConfig

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
PLACEHOLDER_KEY = "your_free_tier_gemini_api_key_here"
RETRY_WAITS_SEC = [2, 4]  # on a busy answer: wait 2 s, then 4 s, then give up
RETRY_STATUS = {429, 503}  # 429 = free-tier rate limit, 503 = model overloaded (both temporary)


class GeminiClient(LLMClient):
    def __init__(self, config: LLMConfig, api_key: str, http_client: httpx.Client | None = None):
        super().__init__(config)
        self.api_key = api_key
        # Tests pass a fake http_client (httpx.MockTransport) so no real call is made.
        self._http_client = http_client

    def _build_request_body(self, messages: list[dict[str, str]]) -> dict:
        """Gemini keeps the system prompt apart and calls the assistant role 'model'."""
        system_parts = [m["content"] for m in messages if m["role"] == "system"]
        contents = []
        for message in messages:
            if message["role"] == "system":
                continue
            role = "model" if message["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": message["content"]}]})

        body = {
            "contents": contents,
            "generationConfig": {
                "temperature": self.config.temperature,
                "maxOutputTokens": self.config.max_tokens,
                "responseMimeType": "application/json",
            },
        }
        if system_parts:
            body["system_instruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        return body

    def _post_once(self, url: str, headers: dict, body: dict) -> tuple[httpx.Response, int]:
        """Send one request. Only the HTTP round trip is timed, so model time stays
        separate from browser time (and from any retry wait)."""
        started = time.perf_counter()
        try:
            if self._http_client is not None:
                response = self._http_client.post(url, headers=headers, json=body)
            else:
                with httpx.Client(timeout=self.config.timeout_sec) as client:
                    response = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise LLMClientError(f"Network error calling Gemini: {exc}") from exc
        return response, int(round((time.perf_counter() - started) * 1000))

    def generate(self, messages: list[dict[str, str]]) -> LLMResponse:
        if not self.api_key or self.api_key == PLACEHOLDER_KEY:
            raise LLMClientError(
                "GEMINI_API_KEY is not set. Copy .env.example to .env and add your free-tier key."
            )

        url = f"{GEMINI_API_BASE}/{self.config.model_name}:generateContent"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        body = self._build_request_body(messages)

        # Retry with backoff on 429/503 only. Other errors are not retried: they will not fix themselves.
        for wait_sec in RETRY_WAITS_SEC + [None]:
            response, elapsed_ms = self._post_once(url, headers, body)
            if response.status_code not in RETRY_STATUS or wait_sec is None:
                break
            time.sleep(wait_sec)

        if response.status_code >= 400:
            try:
                message = response.json().get("error", {}).get("message", response.text[:400])
            except ValueError:
                message = response.text[:400]
            hint = " (free-tier rate limit, still busy after retrying: wait a minute and try again)" if response.status_code == 429 else ""
            raise LLMClientError(
                f"Gemini error HTTP {response.status_code} for '{self.config.model_name}': {message}{hint}"
            )

        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMClientError("Gemini returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            raise LLMClientError("Gemini returned an empty reply.")

        # Prefer the provider's own token counts; fall back to a labelled estimate.
        usage = data.get("usageMetadata") or {}
        if "promptTokenCount" in usage and "totalTokenCount" in usage:
            prompt_tokens = int(usage["promptTokenCount"])
            total_tokens = int(usage["totalTokenCount"])
            output_tokens = int(usage.get("candidatesTokenCount", total_tokens - prompt_tokens))
            token_source = "provider"
        else:
            prompt_tokens = estimate_tokens("".join(m["content"] for m in messages))
            output_tokens = estimate_tokens(text)
            total_tokens = prompt_tokens + output_tokens
            token_source = "estimated"

        return LLMResponse(
            text=text,
            configured_model=self.config.model_name,
            model_version=str(data.get("modelVersion") or self.config.model_name),
            prompt_tokens=prompt_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            token_source=token_source,
            model_response_ms=elapsed_ms,
        )
