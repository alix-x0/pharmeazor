"""
Tests for ai_api.Augmentation.ask_orchestrator — KG reasoning orchestrator
harmonized with Generation.GroqOSSClient and Augmentation.rules.
"""

import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

if "fastapi" not in sys.modules:
    try:
        import fastapi  # noqa: F401
    except ImportError:
        fastapi_stub = types.ModuleType("fastapi")

        class _APIRouter:
            def __init__(self, *args, **kwargs):
                pass

            def post(self, *args, **kwargs):
                def _decorator(fn):
                    return fn

                return _decorator

        fastapi_stub.APIRouter = _APIRouter
        sys.modules["fastapi"] = fastapi_stub

from ai_api.Augmentation.ask_orchestrator import (
    _build_prompt,
    _call_llm,
    _extract_keywords,
    _parse_llm_output,
)
from ai_api.Generation.llm_client import GroqOSSClient, LLMConfig


class TestAskOrchestrator(unittest.TestCase):
    def test_extract_keywords_filters_stopwords_and_short_tokens(self):
        kw = _extract_keywords("Quelle est la posologie du Doliprane chez l'adulte ?")
        self.assertIn("posologie", kw)
        self.assertIn("doliprane", kw)
        self.assertNotIn("quelle", kw)

    def test_parse_llm_output_extracts_fenced_json_and_fallback(self):
        parsed = _parse_llm_output('```json\n{"answer": "3g/j", "sources": ["RCP"], "abstained": false}\n```', True)
        self.assertEqual(parsed["answer"], "3g/j")
        self.assertFalse(parsed["abstained"])

        fallback = _parse_llm_output("plain text response", True)
        self.assertEqual(fallback["answer"], "plain text response")
        self.assertTrue(fallback["abstained"])

    def test_call_llm_delegates_to_groq_oss_client_with_system_rules(self):
        sdk = MagicMock()
        sdk.chat.completions.create.return_value = SimpleNamespace(
            model="openai/gpt-oss-120b",
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"answer":"ok","sources":[],"abstained":false}'))],
            usage=None,
        )
        client = GroqOSSClient(LLMConfig(api_key="test", model="openai/gpt-oss-120b"), client=sdk)

        decision = {
            "kept": [],
            "conflicts": [],
            "abstained": True,
            "reason": "no_entity_resolved",
        }
        prompt = _build_prompt("Quelle est la dose ?", decision)
        raw = _call_llm(prompt, client=client)

        self.assertIn('"answer":"ok"', raw)
        sent_messages = sdk.chat.completions.create.call_args.kwargs["messages"]
        self.assertEqual(sent_messages[0]["role"], "system")
        self.assertIn("STRICT GROUNDING ONLY", sent_messages[0]["content"])
        self.assertEqual(sent_messages[1]["role"], "user")
        self.assertIn("ABSTENTION : True", sent_messages[1]["content"])


if __name__ == "__main__":
    unittest.main()
