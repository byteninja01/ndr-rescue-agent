"""LLM fallback classifier behind a one-method interface (SRD §9)."""

import json
import time
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.safety.masking import mask_text


class LLMClassification(BaseModel):
    """Strict JSON schema for LLM fallback output (§9 NLU-2)."""

    intent: Literal[
        "reschedule",
        "address_change",
        "pay_online",
        "refuse",
        "not_ordered",
        "discount_request",
        "opt_out",
        "abuse",
        "off_topic",
        "affirm",
        "deny",
        "human_request",
        "unclear",
    ]
    day_ref: str | None = None
    slot: Literal["morning", "afternoon", "evening"] | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    language: Literal["en", "hi", "hinglish", "ta"] = "en"


class LLMResult(BaseModel):
    """Wrapper including telemetry for llm_calls table."""

    classification: LLMClassification
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


class LLMClassifier:
    """Single-method LLM intent classifier; returns None when no API key is configured."""

    def __init__(
        self,
        *,
        provider: str = "",
        model: str = "",
        api_key: str = "",
        base_url: str = "https://api.openai.com/v1",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._http_client = http_client

    @property
    def enabled(self) -> bool:
        """Return True if an LLM key and model are configured."""
        return bool(self.api_key and self.model)

    async def classify(
        self,
        masked_text: str,
        *,
        state: str,
        reason_code: str,
    ) -> LLMResult | None:
        """Classify masked customer text. Timeout 6s, 1 retry, invalid JSON -> None."""
        if not self.enabled:
            return None

        # Defense-in-depth: re-mask before sending
        safe_text = mask_text(masked_text)
        prompt = (
            "Classify the customer message into JSON with keys: "
            "intent (reschedule|address_change|pay_online|refuse|not_ordered|discount_request|"
            "opt_out|abuse|off_topic|affirm|deny|human_request|unclear), "
            "day_ref (string or null), slot (morning|afternoon|evening|null), "
            "confidence (0..1), language (en|hi|hinglish|ta). "
            f"State={state}, Reason={reason_code}. Message={safe_text!r}"
        )

        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}

        client = self._http_client or httpx.AsyncClient(timeout=httpx.Timeout(6.0))
        owns_client = self._http_client is None
        try:
            for attempt in range(2):
                t0 = time.monotonic()
                try:
                    if self.provider == "gemini":
                        gem_url = (
                            f"https://generativelanguage.googleapis.com/v1beta/models/"
                            f"{self.model}:generateContent?key={self.api_key}"
                        )
                        gem_body = {
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {
                                "temperature": 0.1,
                                "responseMimeType": "application/json",
                            },
                        }
                        resp = await client.post(gem_url, json=gem_body)
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        if resp.status_code >= 500 and attempt == 0:
                            continue
                        if resp.status_code != 200:
                            return None
                        data = resp.json()
                        content = data["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = LLMClassification.model_validate(json.loads(content))
                        meta = data.get("usageMetadata") or {}
                        return LLMResult(
                            classification=parsed,
                            model=self.model,
                            input_tokens=int(meta.get("promptTokenCount", 0)),
                            output_tokens=int(meta.get("candidatesTokenCount", 0)),
                            latency_ms=latency_ms,
                        )

                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=body,
                        headers=headers,
                    )
                    latency_ms = int((time.monotonic() - t0) * 1000)
                    if resp.status_code >= 500 and attempt == 0:
                        continue
                    if resp.status_code != 200:
                        return None
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    parsed = LLMClassification.model_validate(json.loads(content))
                    usage = data.get("usage") or {}
                    return LLMResult(
                        classification=parsed,
                        model=self.model,
                        input_tokens=int(usage.get("prompt_tokens", 0)),
                        output_tokens=int(usage.get("completion_tokens", 0)),
                        latency_ms=latency_ms,
                    )
                except (httpx.TimeoutException, httpx.TransportError):
                    if attempt == 0:
                        continue
                    return None
                except (KeyError, IndexError, json.JSONDecodeError, ValidationError):
                    return None
        finally:
            if owns_client:
                await client.aclose()
        return None
