"""
Tests for ai_api.Augmentation.ask_orchestrator — KG reasoning orchestrator
using KG inference rules and Generation.GroqOSSClient.
"""

import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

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
    _enforce_citations,
    _extract_keywords,
    _fetch_subgraph,
    _parse_llm_output,
    _resolve_entities,
    ask_question,
)
from ai_api.Augmentation import ask_orchestrator as orchestrator_module
from ai_api.Augmentation.rules import ABSTENTION_MARKER, audit_source_citations
from ai_api.Generation.llm_client import GroqOSSClient, LLMConfig


class TestAskOrchestrator(unittest.TestCase):
    def test_extract_keywords_filters_stopwords_and_short_tokens(self):
        kw = _extract_keywords("Quelle est la posologie du Doliprane chez l'adulte ?")
        self.assertIn("posologie", kw)
        self.assertIn("doliprane", kw)
        self.assertNotIn("quelle", kw)

    def test_parse_llm_output_extracts_fenced_json_and_fallback(self):
        parsed = _parse_llm_output(
            '```json\n{"answer": "3g/j", "sources": ["RCP"], "abstained": false}\n```',
            True,
        )
        self.assertEqual(parsed["answer"], "3g/j")
        self.assertFalse(parsed["abstained"])

        fallback = _parse_llm_output("plain text response", True)
        self.assertEqual(fallback["answer"], "plain text response")
        self.assertTrue(fallback["abstained"])

    def test_call_llm_delegates_to_groq_oss_client_with_kg_prompt(self):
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
        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0]["role"], "user")
        self.assertIn("ABSTENTION : True", sent_messages[0]["content"])

    def test_resolve_entities_tags_matched_keyword(self):
        session = MagicMock()
        session.execute_read.side_effect = lambda fn, *a, **kw: fn(session, *a, **kw)
        session.run.return_value = [
            {
                "id": "doliprane",
                "name": "DOLIPRANE",
                "entity_type": "DRUG",
                "matched_keyword": "doliprane",
            }
        ]
        driver = MagicMock()
        driver.session.return_value.__enter__.return_value = session

        entities = _resolve_entities(driver, ["doliprane"])

        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0]["matched_keyword"], "doliprane")
        cypher_query = session.run.call_args.args[0]
        self.assertIn("matched_keyword", cypher_query)

    def test_fetch_subgraph_uses_1_to_4_hops_for_multiple_entities(self):
        session = MagicMock()
        session.execute_read.side_effect = lambda fn, *a, **kw: fn(session, *a, **kw)
        session.run.side_effect = [
            [{"start_name": "DOLIPRANE"}],
            [{"hops": [{"subject": "DOLIPRANE", "relation": "CONTAINS_ACTIVE_INGREDIENT", "object": "PARACÉTAMOL"}]}],
        ]
        driver = MagicMock()
        driver.session.return_value.__enter__.return_value = session

        rows, paths = _fetch_subgraph(driver, ["doliprane", "advil"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(len(paths), 1)
        path_query = session.run.call_args_list[1].args[0]
        self.assertIn("[r*1..4]", path_query)

    def test_fetch_subgraph_uses_1_to_3_hops_for_single_entity(self):
        session = MagicMock()
        session.execute_read.side_effect = lambda fn, *a, **kw: fn(session, *a, **kw)
        session.run.side_effect = [
            [{"start_name": "DOLIPRANE"}],
            [{"hops": [{"subject": "DOLIPRANE", "relation": "CONTAINS_ACTIVE_INGREDIENT", "object": "PARACÉTAMOL"}]}],
        ]
        driver = MagicMock()
        driver.session.return_value.__enter__.return_value = session

        rows, paths = _fetch_subgraph(driver, ["doliprane"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(len(paths), 1)
        path_query = session.run.call_args_list[1].args[0]
        self.assertIn("[r*1..3]", path_query)

    def test_build_prompt_includes_multi_step_chains_section(self):
        decision = {
            "kept": [],
            "conflicts": [],
            "chains": [
                {
                    "start": "DOLIPRANE",
                    "end": "IBUPROFÈNE",
                    "num_hops": 2,
                    "summary": "DOLIPRANE -[CONTAINS_ACTIVE_INGREDIENT]-> PARACÉTAMOL -[INTERACTS_WITH]-> IBUPROFÈNE",
                    "sources": ["RCP ANPP"],
                    "severities": ["PRECAUTION_D_EMPLOI"],
                    "weakest_authority": 1,
                    "hops": [
                        {
                            "subject": "DOLIPRANE",
                            "relation": "CONTAINS_ACTIVE_INGREDIENT",
                            "object": "PARACÉTAMOL",
                            "description": "",
                            "source_doc": "RCP ANPP",
                            "source_authority": "ANPP_RCP",
                            "severity": None,
                        }
                    ],
                }
            ],
            "chain_conflicts": [],
            "abstained": False,
            "reason": None,
        }
        prompt = _build_prompt("Peut-on associer Doliprane et Ibuprofène ?", decision)
        self.assertIn("CHAÎNES MULTI-ÉTAPES :", prompt)
        self.assertIn("CONFLITS DE CHAÎNES :", prompt)
        self.assertIn("DOLIPRANE -[CONTAINS_ACTIVE_INGREDIENT]-> PARACÉTAMOL", prompt)

    def test_enforce_citations_appends_known_sources(self):
        answer, audit = _enforce_citations("La dose est de 3 g/j.", ["a/b.json"], False)
        self.assertIn("[SOURCE: a/b.json]", answer)
        self.assertTrue(audit["cited"])
        self.assertTrue(audit["repaired"])
        self.assertEqual(audit["invalid"], [])

    def test_enforce_citations_rejects_fabricated_path(self):
        answer, audit = _enforce_citations(
            "Dose 3 g/j [SOURCE: fake/missing.json].",
            ["01_paracetamol/001_DOLIPRANE.json"],
            False,
        )
        self.assertNotIn("fake/missing.json", answer)
        self.assertIn("[SOURCE: 01_paracetamol/001_DOLIPRANE.json]", answer)
        self.assertEqual(audit["invalid"], ["fake/missing.json"])
        self.assertTrue(audit["repaired"])

    def test_enforce_citations_keeps_valid_citation_without_repair(self):
        answer, audit = _enforce_citations(
            "Dose 3 g/j [SOURCE: 01_paracetamol/001_DOLIPRANE.json].",
            ["01_paracetamol/001_DOLIPRANE.json"],
            False,
        )
        self.assertEqual(answer, "Dose 3 g/j [SOURCE: 01_paracetamol/001_DOLIPRANE.json].")
        self.assertFalse(audit["repaired"])
        self.assertTrue(audit["cited"])

    def test_enforce_citations_abstention_has_marker_and_no_citation(self):
        answer, audit = _enforce_citations(
            "Pas de données [SOURCE: 01_paracetamol/001_DOLIPRANE.json].",
            ["01_paracetamol/001_DOLIPRANE.json"],
            True,
        )
        self.assertNotIn("[SOURCE:", answer)
        self.assertIn(ABSTENTION_MARKER, answer)
        self.assertFalse(audit["cited"])

    def test_audit_source_citations_matches_suffix_paths(self):
        audit = audit_source_citations(
            "[SOURCE: 001_DOLIPRANE.json]",
            ["01_paracetamol/1_1/001_DOLIPRANE.json"],
        )
        self.assertTrue(audit["cited"])
        self.assertEqual(audit["invalid"], [])

    def test_resolve_entities_prefers_exact_match_over_contains_variants(self):
        session = MagicMock()
        session.execute_read.side_effect = lambda fn, *a, **kw: fn(session, *a, **kw)
        session.run.return_value = [
            {"id": "drug_doliprane", "name": "DOLIPRANE", "entity_type": "DRUG", "matched_keyword": "doliprane"},
            {"id": "drug_codoliprane", "name": "CODOLIPRANE", "entity_type": "DRUG", "matched_keyword": "doliprane"},
            {"id": "drug_doliprane_1000", "name": "DOLIPRANE 1000 MG", "entity_type": "DRUG", "matched_keyword": "doliprane"},
        ]
        driver = MagicMock()
        driver.session.return_value.__enter__.return_value = session

        entities = _resolve_entities(driver, ["doliprane"])

        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0]["id"], "drug_doliprane")


class TestAskQuestionConflictPayload(unittest.IsolatedAsyncioTestCase):
    async def test_conflicting_question_returns_versions_and_resolved_conflicts(self):
        rows = [
            {
                "start_name": "DOLIPRANE", "start_type": "DRUG",
                "r1_type": "CONTAINS_ACTIVE_INGREDIENT",
                "r1_props": {
                    "source_doc": "01_paracetamol/2_2/001_DOLIPRANE.json",
                    "source_authority": "ANPP_RCP",
                    "collection_date": "2026-11-10",
                    "description": "Doliprane contient du paracétamol.",
                },
                "mid_name": "PARACÉTAMOL", "mid_type": "ACTIVE_INGREDIENT",
                "r2_type": "HAS_MAX_DOSE",
                "r2_props": {
                    "source_doc": "01_paracetamol/2_2/001_DOLIPRANE.json",
                    "source_authority": "ANPP_RCP",
                    "collection_date": "2026-11-10",
                    "description": "Dose maximale : 4 g par jour.",
                },
                "end_name": "4 g/jour", "end_type": "DOSAGE_RULE",
            },
            {
                "start_name": "DOLIPRANE", "start_type": "DRUG",
                "r1_type": "CONTAINS_ACTIVE_INGREDIENT",
                "r1_props": {
                    "source_doc": "01_paracetamol/1_1/009_DOLIPRANE.json",
                    "source_authority": "PROFESSIONNEL_ALGERIEN",
                    "collection_date": "2025-06-01",
                    "description": "Doliprane contient du paracétamol.",
                },
                "mid_name": "PARACÉTAMOL", "mid_type": "ACTIVE_INGREDIENT",
                "r2_type": "HAS_MAX_DOSE",
                "r2_props": {
                    "source_doc": "01_paracetamol/1_1/009_DOLIPRANE.json",
                    "source_authority": "PROFESSIONNEL_ALGERIEN",
                    "collection_date": "2025-06-01",
                    "description": "Dose maximale : 3 g par jour.",
                },
                "end_name": "3 g/jour", "end_type": "DOSAGE_RULE",
            },
        ]
        entities = [
            {
                "id": "doliprane",
                "name": "DOLIPRANE",
                "entity_type": "DRUG",
                "matched_keyword": "doliprane",
            }
        ]
        driver = MagicMock()

        with (
            patch.object(orchestrator_module, "_open_driver", return_value=driver),
            patch.object(orchestrator_module, "_resolve_entities", return_value=entities),
            patch.object(orchestrator_module, "_fetch_subgraph", return_value=(rows, [])),
            patch.object(
                orchestrator_module,
                "_call_llm",
                return_value='{"answer": "La dose maximale est indiquée dans les sources.", "sources": [], "abstained": false}',
            ),
        ):
            result = await ask_question(
                "Quelle est la dose maximale du Doliprane ?"
            )

        self.assertGreaterEqual(len(result["versions"]), 2)
        self.assertEqual(
            len({version["version_id"] for version in result["versions"]}),
            len(result["versions"]),
        )
        self.assertEqual(len(result["conflicts"]), 1)
        conflict = result["conflicts"][0]
        self.assertEqual(conflict["value_a"], "4 g/jour")
        self.assertEqual(conflict["value_b"], "3 g/jour")
        self.assertEqual(conflict["winner"], "4 g/jour")
        self.assertEqual(conflict["rule"], "P1_SOURCE_AUTHORITY")
        self.assertEqual(
            conflict["dates"], ["2026-11-10", "2025-06-01"]
        )
        self.assertIn("Divergences entre sources", result["answer"])
        self.assertIn("P1_SOURCE_AUTHORITY", result["answer"])
        self.assertEqual(result["trace"]["num_versions"], len(result["versions"]))
        driver.close.assert_called_once()

    async def test_greeting_bypasses_neo4j_and_returns_no_sources(self):
        with patch.object(orchestrator_module, "_open_driver") as open_driver_mock:
            result = await ask_question("hi")
        open_driver_mock.assert_not_called()
        self.assertFalse(result["abstained"])
        self.assertEqual(result["reason"], "greeting")
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["facts_used"], [])
        self.assertEqual(result["rules_applied"], ["GREETING_BYPASS"])
        self.assertIn("Pharmeazor AI", result["answer"])


if __name__ == "__main__":
    unittest.main()
