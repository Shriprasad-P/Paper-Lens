"""Direct local MLX VLM provider; no API endpoint or credentials."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .provider import AIProvider, AIProviderError, _decode_json

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)
_STDERR_TAIL_CHARS = 4000


class LocalMLXVLMProvider(AIProvider):
    def __init__(self, *, model: str, python: str | None, timeout: float) -> None:
        self.model = model
        self.python = python or sys.executable
        self.timeout = timeout
        self._lock = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._stderr_tail = ""

    async def _drain_stderr(self, stream: asyncio.StreamReader) -> None:
        # Keep draining so a chatty model load can never fill the pipe and stall the runner.
        try:
            while chunk := await stream.read(4096):
                self._stderr_tail = (self._stderr_tail + chunk.decode("utf-8", "replace"))[-_STDERR_TAIL_CHARS:]
        except Exception:  # noqa: BLE001 - diagnostics only
            return

    async def _stop(self) -> None:
        if self._process is not None and self._process.returncode is None:
            self._process.kill()
            await self._process.wait()
        self._process = None
        task, self._stderr_task = self._stderr_task, None
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=1)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                task.cancel()

    def _unavailable_message(self, exc: BaseException) -> str:
        tail = self._stderr_tail
        if tail:
            logger.warning("Local MLX runner failed (python=%s): %s", self.python, tail[-500:].strip())
        if "No module named" in tail and "mlx" in tail:
            return f"The local MLX model could not start: {self.python} has no mlx-vlm. Install it there or set PAPERLENS_VLM_PYTHON."
        if isinstance(exc, (FileNotFoundError, PermissionError)):
            return f"The local MLX model could not start: {self.python} cannot be run. Set PAPERLENS_VLM_PYTHON to a Python that has mlx-vlm."
        return "The local MLX model is unavailable or returned no usable response."

    async def close(self) -> None:
        async with self._lock:
            await self._stop()

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        text = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        return await self._request(text)

    async def generate_image(self, prompt: str, image: str) -> str:
        return await self._request(prompt, image=image)

    async def _request(self, prompt: str, *, image: str | None = None) -> str:
        async with self._lock:
            try:
                if self._process is None or self._process.returncode is not None:
                    runner = Path(__file__).parents[1] / "extraction" / "vlm_runner.py"
                    self._stderr_tail = ""
                    self._process = await asyncio.create_subprocess_exec(
                        self.python, str(runner), "--stream", self.model,
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    assert self._process.stdout is not None and self._process.stderr is not None
                    self._stderr_task = asyncio.create_task(self._drain_stderr(self._process.stderr))
                    ready = await asyncio.wait_for(self._process.stdout.readline(), timeout=max(self.timeout, 180))
                    if json.loads(ready).get("ready") is not True:
                        raise ValueError("MLX runner did not start")
                assert self._process.stdin is not None and self._process.stdout is not None
                self._process.stdin.write((json.dumps({"prompt": prompt, "image": image}) + "\n").encode())
                await self._process.stdin.drain()
                response = await asyncio.wait_for(self._process.stdout.readline(), timeout=self.timeout)
                result = json.loads(response)
                if not isinstance(result.get("text"), str) or not result["text"].strip():
                    raise ValueError("MLX runner returned no text")
                return result["text"]
            except asyncio.CancelledError:
                await self._stop()
                raise
            except (OSError, ValueError, json.JSONDecodeError, asyncio.TimeoutError, BrokenPipeError) as exc:
                await self._stop()
                raise AIProviderError(self._unavailable_message(exc), code="UNAVAILABLE") from exc

    async def generate_structured(self, prompt: str, schema: type[T]) -> T:
        request = (
            f"{prompt}\n\nReturn ONLY a JSON object matching this schema exactly. "
            "Include required fields and cite only supplied evidence IDs. "
            f"JSON SCHEMA: {json.dumps(schema.model_json_schema(), ensure_ascii=False)}"
        )
        failure: BaseException | None = None
        for attempt in range(2):
            # Greedy decoding repeats an identical answer, so the retry shows the model what was wrong.
            text = request if failure is None else (
                f"{request}\n\nYour previous answer was not valid ({str(failure)[:200]}). "
                "Return ONLY one complete, valid JSON object that matches the schema."
            )
            try:
                return schema.model_validate(_decode_json(await self.generate(text)))
            except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
                failure = exc
        raise AIProviderError("The local MLX model returned invalid structured output.", retryable=False, code="INVALID_RESPONSE") from failure
