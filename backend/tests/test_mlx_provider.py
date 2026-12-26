from __future__ import annotations

import os
import stat
import tempfile
import unittest

from backend.app.ai.mlx_provider import LocalMLXVLMProvider
from backend.app.ai.provider import AIProviderError


def _fake_python(directory: str, body: str) -> str:
    path = os.path.join(directory, "fake-python")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


class LocalMLXProviderStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_mlx_vlm_is_reported_with_the_python_that_was_used(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            python = _fake_python(directory, "echo \"ModuleNotFoundError: No module named 'mlx_vlm'\" >&2\nexit 1")
            provider = LocalMLXVLMProvider(model="fixture-model", python=python, timeout=5)
            with self.assertRaises(AIProviderError) as raised:
                await provider.generate("hello")
            message = str(raised.exception)
            self.assertEqual(raised.exception.code, "UNAVAILABLE")
            self.assertIn("mlx-vlm", message)
            self.assertIn(python, message)
            self.assertIn("PAPERLENS_VLM_PYTHON", message)
            await provider.close()

    async def test_other_startup_failures_keep_the_generic_message(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            python = _fake_python(directory, "echo 'Metal device lost' >&2\nexit 1")
            provider = LocalMLXVLMProvider(model="fixture-model", python=python, timeout=5)
            with self.assertRaises(AIProviderError) as raised:
                await provider.generate("hello")
            self.assertIn("unavailable", str(raised.exception))
            self.assertNotIn("Metal device lost", str(raised.exception))
            await provider.close()


class _ScriptedProvider(LocalMLXVLMProvider):
    """Returns canned model texts so structured-output handling can be tested without a model."""

    def __init__(self, replies: list[str]) -> None:
        super().__init__(model="fixture-model", python="unused", timeout=5)
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        self.prompts.append(prompt)
        return self.replies.pop(0)


class StructuredOutputRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_invalid_json_answer_is_retried_with_the_parse_error_shown_to_the_model(self) -> None:
        from pydantic import BaseModel

        class Answer(BaseModel):
            word: str

        provider = _ScriptedProvider(['{"word": "a" "b"}', '{"word": "ready"}'])
        result = await provider.generate_structured("Say a word.", Answer)
        self.assertEqual(result.word, "ready")
        self.assertEqual(len(provider.prompts), 2)
        self.assertIn("not valid", provider.prompts[1])
        self.assertIn("Say a word.", provider.prompts[1])

    async def test_two_invalid_answers_still_fail_with_the_same_error(self) -> None:
        from pydantic import BaseModel

        class Answer(BaseModel):
            word: str

        provider = _ScriptedProvider(["not json", "still not json"])
        with self.assertRaises(AIProviderError) as raised:
            await provider.generate_structured("Say a word.", Answer)
        self.assertEqual(raised.exception.code, "INVALID_RESPONSE")
        self.assertEqual(len(provider.prompts), 2)

    async def test_a_valid_first_answer_makes_one_call(self) -> None:
        from pydantic import BaseModel

        class Answer(BaseModel):
            word: str

        provider = _ScriptedProvider(['{"word": "ok"}'])
        await provider.generate_structured("Say a word.", Answer)
        self.assertEqual(len(provider.prompts), 1)
