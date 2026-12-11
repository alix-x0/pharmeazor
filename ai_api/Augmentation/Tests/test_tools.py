"""
Unit & mocked-HTTP tests for ai_api.Tools and orchestrator tool integration.
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

import requests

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

if "openai" not in sys.modules:
    try:
        import openai  # noqa: F401
    except ImportError:
        openai_stub = types.ModuleType("openai")
        openai_stub.OpenAI = MagicMock
        openai_stub.OpenAIError = Exception
        sys.modules["openai"] = openai_stub

from ai_api.Augmentation import ask_orchestrator as orch
from ai_api.Tools.drug_lookup import drug_name_lookup
from ai_api.Tools.registry import TOOL_SCHEMAS, detect_and_run_tools, execute_tool
from ai_api.Tools.renal_clearance import renal_clearance


class TestRenalClearanceTool(unittest.TestCase):
    def test_cockcroft_gault_known_male_and_female_cases(self):
        # ((140 - 70) * 70) / (72 * 1.2) = 4900 / 86.4 = 56.7129... -> 56.71
        res_m = renal_clearance(age=70, weight_kg=70, sex="male", creatinine_mg_dl=1.2)
        self.assertEqual(res_m["crcl_ml_min"], 56.71)
        self.assertEqual(res_m["sex_factor"], 1.0)
        self.assertIn("moderately decreased", res_m["renal_function_category"])

        # Female factor 0.85 -> 56.7129... * 0.85 = 48.21
        res_f = renal_clearance(age=70, weight_kg=70, sex="femme", creatinine_mg_dl=1.2)
        self.assertEqual(res_f["crcl_ml_min"], 48.21)
        self.assertEqual(res_f["sex_factor"], 0.85)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            renal_clearance(age=0, weight_kg=70, sex="male", creatinine_mg_dl=1.0)
        with self.assertRaises(ValueError):
            renal_clearance(age=50, weight_kg=70, sex="unknown", creatinine_mg_dl=1.0)


class TestDrugNameLookupTool(unittest.TestCase):
    @patch("ai_api.Tools.drug_lookup.requests.get")
    def test_rxnorm_success(self, mock_get):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "drugGroup": {
                "conceptGroup": [
                    {
                        "tty": "BN",
                        "conceptProperties": [
                            {"rxcui": "202433", "name": "Tylenol", "synonym": "Acetaminophen"}
                        ],
                    }
                ]
            }
        }
        mock_get.return_value = resp

        res = drug_name_lookup("TYLENOL")
        self.assertTrue(res["found"])
        self.assertEqual(res["source"], "rxnorm")
        self.assertIsNone(res["error"])
        self.assertEqual(res["matches"][0]["rxcui"], "202433")

    @patch("ai_api.Tools.drug_lookup.requests.get")
    def test_rxnorm_timeout_falls_back_cleanly(self, mock_get):
        mock_get.side_effect = requests.exceptions.Timeout("timed out")
        res = drug_name_lookup("TYLENOL")
        self.assertFalse(res["found"])
        self.assertEqual(res["source"], "offline_fallback")
        self.assertIn("timed out", res["error"])

    @patch("ai_api.Tools.drug_lookup.requests.get")
    def test_rxnorm_malformed_json_falls_back_cleanly(self, mock_get):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = ["not", "a", "dict"]
        mock_get.return_value = resp

        res = drug_name_lookup("TYLENOL")
        self.assertFalse(res["found"])
        self.assertEqual(res["source"], "offline_fallback")
        self.assertIn("Malformed RxNorm", res["error"])


class TestToolRegistryAndOrchestrator(unittest.TestCase):
    def test_schemas_and_trace_shape(self):
        names = {s["function"]["name"] for s in TOOL_SCHEMAS}
        self.assertEqual(names, {"renal_clearance", "drug_name_lookup"})

        res, trace = execute_tool(
            "renal_clearance",
            {"age": 70, "weight_kg": 70, "sex": "male", "creatinine_mg_dl": 1.2},
        )
        self.assertEqual(res["crcl_ml_min"], 56.71)
        for key in ("name", "arguments", "result", "latency_ms", "error"):
            self.assertIn(key, trace)
        self.assertIsNone(trace["error"])

    @patch("ai_api.Augmentation.ask_orchestrator._call_llm")
    @patch("ai_api.Augmentation.ask_orchestrator._fetch_subgraph", return_value=([], []))
    @patch("ai_api.Augmentation.ask_orchestrator._resolve_entities", return_value=[])
    @patch("ai_api.Augmentation.ask_orchestrator._open_driver")
    def test_ask_question_uses_renal_tool_and_survives_lookup_failure(
        self, mock_driver, _mock_ent, _mock_sub, mock_llm
    ):
        mock_driver.return_value = MagicMock()
        mock_llm.return_value = json.dumps(
            {
                "answer": "La clairance estimée est de 56.71 mL/min [SOURCE: tool:renal_clearance].",
                "sources": ["tool:renal_clearance"],
                "abstained": False,
            }
        )
        out = asyncio.run(
            orch.ask_question(
                "Quelle est la clairance rénale Cockcroft-Gault d'un homme de 70 ans, 70 kg, créatinine 1.2 mg/dL ?"
            )
        )
        self.assertFalse(out["abstained"])
        self.assertEqual(len(out["trace"]["tools"]), 1)
        self.assertEqual(out["trace"]["tools"][0]["name"], "renal_clearance")
        self.assertEqual(out["trace"]["tools"][0]["result"]["crcl_ml_min"], 56.71)

        # Even if RxNorm times out, /ask still works cleanly without raising
        with patch("ai_api.Tools.drug_lookup.requests.get", side_effect=requests.exceptions.Timeout("down")):
            mock_llm.return_value = json.dumps(
                {
                    "answer": "Outil RxNorm indisponible.",
                    "sources": [],
                    "abstained": True,
                }
            )
            out_down = asyncio.run(orch.ask_question('Lookup RxNorm pour "TYLENOL"'))
            self.assertEqual(len(out_down["trace"]["tools"]), 1)
            self.assertEqual(out_down["trace"]["tools"][0]["name"], "drug_name_lookup")
            self.assertIn("timed out", out_down["trace"]["tools"][0]["error"])


if __name__ == "__main__":
    unittest.main()
