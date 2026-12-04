"""
Tests for ai_api.Augmentation.llm_client — Groq gpt-oss-120b config and calls.
"""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openai import OpenAIError

from ai_api.Augmentation.llm_client import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    GroqOSSClient,
    LLMConfig,
)


class TestLLMConfig(unittest.TestCase):
    def test_from_env_reads_dotenv_file_and_supports_ai_model_alias(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "GROQ_API_KEY=test_secret_key\n"
                "GROQ_BASE_URL=https://api.groq.com/openai/v1\n"
                "AI_MODEL=openai/gpt-oss-120b\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                cfg = LLMConfig.from_env(env_file=env_path)

        self.assertEqual(cfg.api_key, "test_secret_key")
        self.assertEqual(cfg.base_url, "https://api.groq.com/openai/v1")
        self.assertEqual(cfg.model, "openai/gpt-oss-120b")
        self.assertEqual(cfg.temperature, 0.0)
        self.assertNotIn("test_secret_key", repr(cfg))

    def test_from_env_prefers_os_environ_over_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text("GROQ_API_KEY=from_file\n", encoding="utf-8")
            with patch.dict(
                os.environ,
                {"GROQ_API_KEY": "from_env", "GROQ_MODEL": "openai/gpt-oss-120b"},
                clear=True,
            ):
                cfg = LLMConfig.from_env(env_file=env_path)

        self.assertEqual(cfg.api_key, "from_env")
        self.assertEqual(cfg.base_url, DEFAULT_BASE_URL)
        self.assertEqual(cfg.model, DEFAULT_MODEL)


class TestGroqOSSClient(unittest.TestCase):
    def test_missing_api_key_raises_value_error(self):
        cfg = LLMConfig(api_key=None)
        client = GroqOSSClient(config=cfg)
        with self.assertRaises(ValueError):
            client.generate([{"role": "user", "content": "Hello"}])

    def test_empty_messages_raises_value_error(self):
        sdk = MagicMock()
        client = GroqOSSClient(config=LLMConfig(api_key="x"), client=sdk)
        with self.assertRaises(ValueError):
            client.generate([])

    def test_generate_uses_injected_openai_client_and_returns_response(self):
        sdk = MagicMock()
        sdk.chat.completions.create.return_value = SimpleNamespace(
            model="openai/gpt-oss-120b",
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="La dose maximale usuelle est 3000 mg/j [Source 1].")
                )
            ],
            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=20, total_tokens=140),
        )
        cfg = LLMConfig(api_key="secret_key", model="openai/gpt-oss-120b", temperature=0.0)
        client = GroqOSSClient(config=cfg, client=sdk)

        messages = [
            {"role": "system", "content": "Follow rules."},
            {"role": "user", "content": "Posologie?"},
        ]
        result = client.generate(messages)

        sdk.chat.completions.create.assert_called_once_with(
            model="openai/gpt-oss-120b",
            messages=messages,
            temperature=0.0,
        )
        self.assertEqual(result.content, "La dose maximale usuelle est 3000 mg/j [Source 1].")
        self.assertEqual(result.model, "openai/gpt-oss-120b")
        self.assertEqual(
            result.usage,
            {"prompt_tokens": 120, "completion_tokens": 20, "total_tokens": 140},
        )

    def test_generate_wraps_openai_error_without_leaking_key(self):
        sdk = MagicMock()
        sdk.chat.completions.create.side_effect = OpenAIError("bad gateway")
        client = GroqOSSClient(config=LLMConfig(api_key="super_secret_123"), client=sdk)

        with self.assertRaises(RuntimeError) as ctx:
            client.generate([{"role": "user", "content": "test"}])

        self.assertNotIn("super_secret_123", str(ctx.exception))

    def test_generate_raises_on_empty_completion_content(self):
        sdk = MagicMock()
        sdk.chat.completions.create.return_value = SimpleNamespace(
            model="openai/gpt-oss-120b",
            choices=[SimpleNamespace(message=SimpleNamespace(content="   "))],
            usage=None,
        )
        client = GroqOSSClient(config=LLMConfig(api_key="k"), client=sdk)

        with self.assertRaises(RuntimeError):
            client.generate([{"role": "user", "content": "test"}])


if __name__ == "__main__":
    unittest.main()
