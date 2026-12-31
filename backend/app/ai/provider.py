"""AI provider abstraction and OpenAI-compatible adapter."""

from __future__ import annotations

import json
import asyncio
import logging
import random
from abc import ABC, abstractmethod
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..core.config import Settings

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger("paperlens.provider")


class AIProviderError(Exception):
    """Safe provider failure without credentials or response contents."""

    def __init__(self, message: str, *, retryable: bool = True, code: str = "UNAVAILABLE") -> None:
        super().__init__(message)
        self.retryable = retryable
        self.code = code


class AIProvider(ABC):
    @abstractmethod
    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        """Generate plain text from a provider."""

    @abstractmethod
    async def generate_structured(self, prompt: str, schema: type[T]) -> T:
        """Generate and validate one Pydantic object."""


class OpenAICompatibleProvider(AIProvider):
    """Adapter for OpenAI-compatible chat-completions APIs."""

    temperature: float | None = 0
    # The local evaluation runs keep replies to 512 tokens. Whole chapters need more.
    short_local_replies = True

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout: float = 60.0,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = httpx.Timeout(timeout)
        self.max_retries = max(0, min(max_retries, 3))
        self.transport = transport

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        if not self.api_key:
            raise AIProviderError("AI provider credentials are unavailable.", retryable=False, code="AUTHENTICATION")
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        # Qwen3 exposes an optional reasoning channel.  Disable it for the
        # structured PaperLens contract so local evaluation is deterministic
        # and bounded; the returned content remains ordinary JSON.
        if self.short_local_replies and self.base_url.startswith(("http://127.0.0.1", "http://localhost")):
            payload["think"] = False
            payload["top_p"] = 1
            payload["max_tokens"] = 512
            payload["options"] = {"num_predict": 512}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
                follow_redirects=True,
                transport=self.transport,
            ) as client:
                response = await client.post("/chat/completions", json=payload)
                response.raise_for_status()
                body = response.json()
                content = body["choices"][0]["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("empty provider content")
                return content
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            retryable = status_code == 429 or status_code >= 500 or status_code == 408
            code = "RATE_LIMIT" if status_code == 429 else "TIMEOUT" if status_code == 408 else "UNAVAILABLE" if retryable else "AUTHENTICATION" if status_code in {401, 403} else "INVALID_RESPONSE"
            raise AIProviderError("The AI provider request failed.", retryable=retryable, code=code) from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError("The AI provider request timed out.", code="TIMEOUT") from exc
        except httpx.RequestError as exc:
            raise AIProviderError("The AI provider is unavailable.", code="UNAVAILABLE") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIProviderError("The AI provider returned an invalid response.", retryable=False, code="INVALID_RESPONSE") from exc

    async def generate_structured(self, prompt: str, schema: type[T]) -> T:
        last_error: Exception | None = None
        request_prompt = prompt
        for attempt in range(self.max_retries + 1):
            try:
                raw = await self.generate(request_prompt)
                return schema.model_validate(_decode_json(raw))
            except AIProviderError as exc:
                if not exc.retryable:
                    raise
                last_error = exc
                if attempt < self.max_retries:
                    logger.warning("provider_retry code=%s attempt=%d", exc.code, attempt + 1)
                    await asyncio.sleep(min(4.0, (2**attempt) * 0.25 + random.uniform(0, 0.1)))
                    request_prompt = (
                        f"{prompt}\n\nThe provider request failed transiently. Retry and return only valid JSON "
                        f"matching this schema:\n{json.dumps(schema.model_json_schema())}"
                    )
            except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    logger.warning("provider_retry code=INVALID_RESPONSE attempt=%d", attempt + 1)
                    await asyncio.sleep(min(4.0, (2**attempt) * 0.25 + random.uniform(0, 0.1)))
                    request_prompt = (
                        f"{prompt}\n\nYour previous output failed schema validation. "
                        f"Return only valid JSON matching this schema:\n{json.dumps(schema.model_json_schema())}"
                    )
        raise AIProviderError("The AI provider returned invalid structured output.", retryable=False, code="INVALID_RESPONSE") from last_error


class OllamaAIProvider(OpenAICompatibleProvider):
    """Native loopback Ollama adapter with Qwen reasoning disabled.

    Ollama's OpenAI-compatibility layer does not consistently forward the
    Qwen3 thinking switch.  The native endpoint does, while preserving the
    provider-neutral ``AIProvider`` boundary used by PaperLens.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.base_url = self.base_url.removesuffix("/v1")

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        if not self.api_key:
            raise AIProviderError("AI provider credentials are unavailable.", retryable=False, code="AUTHENTICATION")
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0, "top_p": 1, "num_predict": 512},
        }
        headers = {"Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
                follow_redirects=True,
                transport=self.transport,
            ) as client:
                response = await client.post("/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
                content = body["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("empty provider content")
                return content
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            retryable = status_code == 429 or status_code >= 500 or status_code == 408
            code = "RATE_LIMIT" if status_code == 429 else "TIMEOUT" if status_code == 408 else "UNAVAILABLE" if retryable else "AUTHENTICATION" if status_code in {401, 403} else "INVALID_RESPONSE"
            raise AIProviderError("The local Ollama AI request failed.", retryable=retryable, code=code) from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError("The local Ollama AI request timed out.", code="TIMEOUT") from exc
        except httpx.RequestError as exc:
            raise AIProviderError("The local Ollama AI service is unavailable.", code="UNAVAILABLE") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIProviderError("The local Ollama AI response was invalid.", retryable=False, code="INVALID_RESPONSE") from exc


class UnavailableAIProvider(AIProvider):
    """Explicit provider used when extraction is requested without configuration."""

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        raise AIProviderError("AI provider credentials are unavailable.", retryable=False, code="AUTHENTICATION")

    async def generate_structured(self, prompt: str, schema: type[T]) -> T:
        raise AIProviderError("AI provider credentials are unavailable.", retryable=False, code="AUTHENTICATION")


def create_ai_provider(settings: Settings) -> AIProvider:
    provider = settings.ai_provider.lower().strip()
    if provider == "mlx_vlm":
        from .mlx_provider import LocalMLXVLMProvider

        return LocalMLXVLMProvider(
            model=settings.vlm_model,
            python=settings.vlm_python,
            timeout=settings.ai_request_timeout,
        )
    if provider in {"none", "disabled"}:
        return UnavailableAIProvider()
    # Ollama's OpenAI-compatible endpoint is local and does not require a
    # hosted credential.  Keep the shared adapter while supplying a harmless
    # loopback sentinel only for the adapter's auth-header contract.
    api_key = settings.ai_api_key
    base_url = settings.ai_base_url
    if provider in {"ollama", "ollama_local", "local_ollama", "mlx", "mlx_lm"}:
        api_key = api_key or "local-paperlens"
        if not base_url or base_url.rstrip("/") == "https://api.openai.com/v1":
            base_url = "http://127.0.0.1:8080/v1" if provider in {"mlx", "mlx_lm"} else "http://127.0.0.1:11434/v1"
        if provider in {"mlx", "mlx_lm"}:
            return OpenAICompatibleProvider(
                api_key=api_key,
                model=settings.ai_model,
                base_url=base_url,
                timeout=settings.ai_request_timeout,
                max_retries=settings.ai_max_retries,
            )
        return OllamaAIProvider(
            api_key=api_key,
            model=settings.ai_model,
            base_url=base_url,
            timeout=settings.ai_request_timeout,
            max_retries=settings.ai_max_retries,
        )
    return OpenAICompatibleProvider(
        api_key=api_key,
        model=settings.ai_model,
        base_url=base_url,
        timeout=settings.ai_request_timeout,
        max_retries=settings.ai_max_retries,
    )


def _decode_json(raw: str) -> Any:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.removeprefix("```").removeprefix("json").removesuffix("```").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        repaired = _insert_missing_commas(cleaned)
        if repaired == cleaned:
            raise
        return json.loads(repaired)


def _insert_missing_commas(text: str) -> str:
    """Add commas that a small model left out between two JSON values.

    Purely syntactic: only whitespace-separated neighbours outside of strings are touched,
    so no value is ever changed.  Valid JSON never reaches this function.
    """

    out: list[str] = []
    in_string = False
    escaped = False
    previous = ""  # last significant character outside strings
    for char in text:
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
                previous = '"'
            continue
        if char.isspace():
            out.append(char)
            continue
        starts_value = char in '{["' or char.isdigit() or char == "-" or char in "tfn"
        ends_value = previous in '}]"' or previous.isalnum()
        if starts_value and ends_value and out and out[-1].isspace():
            # a value that directly follows another value, separated only by whitespace
            index = len(out) - 1
            while index >= 0 and out[index].isspace():
                index -= 1
            out.insert(index + 1, ",")
        out.append(char)
        if char == '"':
            in_string = True
        else:
            previous = char
    return "".join(out)
