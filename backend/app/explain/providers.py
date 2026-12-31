"""Model connections that wait out a busy service, stop at a used-up quota and say why a request was refused."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import TypeVar

import httpx
from pydantic import BaseModel

from ..ai.provider import AIProviderError, OpenAICompatibleProvider

BUSY_WAITS = (10, 30, 60, 120, 120)
# For leaving it running: each refusal may use up free quota, so try rarely for about three hours.
PATIENT_WAITS = (60, 600, 1200, 1800, 3600, 3600)
logger = logging.getLogger("paperlens.explain")
T = TypeVar("T", bound=BaseModel)


def _daily_quota_used(error: AIProviderError) -> bool:
    """Google names the exhausted quota in the reply, for example GenerateRequestsPerDayPerProjectPerModel-FreeTier."""

    cause = error.__cause__
    return error.code == "RATE_LIMIT" and isinstance(cause, httpx.HTTPStatusError) and "PerDay" in cause.response.text


def _refusal(response: httpx.Response, key: str | None) -> str:
    """The service's own reason, such as an invalid key, with anything that looks like a key removed."""

    try:
        body = response.json()
        error = (body[0] if isinstance(body, list) else body)["error"]
        reason = error if isinstance(error, str) else str(error["message"])
    except (ValueError, KeyError, IndexError, TypeError):
        reason = ""
    if key:
        reason = reason.replace(key, "[key]")
    reason = " ".join(re.sub(r"\b(?:AIza|sk-)[\w*-]+", "[key]", reason).split())[:300]
    return f"refused the request ({response.status_code})" + (f": {reason}" if reason else ".")


class PatientProvider(OpenAICompatibleProvider):
    """The app's adapter only shows the schema after a failure; here every request is paid for, so show it first."""

    wait = staticmethod(asyncio.sleep)
    busy_waits: tuple[int, ...] = BUSY_WAITS
    short_local_replies = False
    _gave_up: AIProviderError | None = None

    def _stop(self, message: str, code: str) -> AIProviderError:
        # The chapter writer retries once on any error. Remembering this one keeps that from spending more requests.
        self._gave_up = AIProviderError(message, retryable=False, code=code)
        return self._gave_up

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        """Free models are often busy for minutes, far longer than the app's own quick retries allow for."""

        if self._gave_up is not None:
            raise self._gave_up
        for seconds in (*self.busy_waits, None):
            try:
                return await super().generate(prompt, system_prompt)
            except AIProviderError as exc:
                if not exc.retryable:
                    if isinstance(exc.__cause__, httpx.HTTPStatusError):
                        if self.temperature is not None and "temperature" in _refusal(exc.__cause__.response, self.api_key).lower():
                            # Some models only accept their own default.
                            self.temperature = None
                            return await self.generate(prompt, system_prompt)
                        raise self._stop(f"{self.model} {_refusal(exc.__cause__.response, self.api_key)}", exc.code) from exc
                    raise
                if _daily_quota_used(exc):
                    raise self._stop(f"{self.model} has used up today's quota.", exc.code) from exc
                if seconds is None:
                    raise self._stop(f"{self.model} is busy or over its limit ({exc.code}).", exc.code) from exc
                again = f"{seconds} seconds" if seconds <= 120 else f"{seconds // 60} minutes"
                logger.warning("%s is busy (%s). Trying again in %s.", self.model, exc.code, again)
                await self.wait(seconds)
        raise AssertionError("unreachable")

    async def generate_structured(self, prompt: str, schema: type[T]) -> T:
        shown = f"{prompt}\n\nJSON SCHEMA FOR YOUR REPLY\n{json.dumps(schema.model_json_schema())}"
        return await super().generate_structured(shown, schema)


class LocalOllamaProvider(PatientProvider):
    """Ollama on this computer. It is asked for enough room for the whole paper, which it would otherwise cut silently."""

    REPLY_TOKENS = 6_000
    CHARS_PER_TOKEN = 3  # Deliberately low, so the estimate errs towards more room.

    def _client(self, timeout: httpx.Timeout | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout or self.timeout, transport=self.transport, trust_env=False)

    async def context_limit(self) -> int | None:
        """The longest text the model can read, in tokens, or None if Ollama does not say."""

        try:
            async with self._client(httpx.Timeout(15)) as client:
                response = await client.post("/api/show", json={"model": self.model})
                if response.status_code == 404:
                    raise AIProviderError(f"{self.model} is not installed. Run: ollama pull {self.model}", retryable=False, code="INVALID_RESPONSE")
                response.raise_for_status()
                info = response.json().get("model_info") or {}
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            raise AIProviderError("Ollama is not answering. Open Ollama, then try again.", retryable=False, code="UNAVAILABLE") from exc
        return next((value for key, value in info.items() if key.endswith(".context_length") and isinstance(value, int)), None)

    def tokens_for(self, prompt: str) -> int:
        return len(prompt) // self.CHARS_PER_TOKEN + self.REPLY_TOKENS

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        messages = [{"role": "system", "content": system_prompt}] if system_prompt else []
        payload = {
            "model": self.model,
            "messages": [*messages, {"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": self.REPLY_TOKENS, "num_ctx": self.tokens_for(prompt + (system_prompt or ""))},
        }
        try:
            async with self._client() as client:
                response = await client.post("/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
                content = body["message"]["content"]
                if body.get("done_reason") == "length" or not content.strip():
                    raise ValueError("cut off")
                return content
        except httpx.HTTPStatusError as exc:
            raise AIProviderError(f"{self.model} {_refusal(exc.response, None)}", retryable=False, code="INVALID_RESPONSE") from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError(f"{self.model} took too long on this computer. A smaller model may work.", retryable=False, code="TIMEOUT") from exc
        except httpx.RequestError as exc:
            raise AIProviderError("Ollama is not answering. Open Ollama, then try again.", retryable=False, code="UNAVAILABLE") from exc
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise AIProviderError(f"{self.model} gave a reply that was cut off or empty.", retryable=False, code="INVALID_RESPONSE") from exc
