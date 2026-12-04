"""
Tests for ai_api.Augmentation.rules — AI clinical grounding rules and prompts.
"""

import unittest

from ai_api.Augmentation.rules import (
    ABSTENTION_MESSAGES,
    PHARMEAZOR_SYSTEM_RULES,
    build_rag_messages,
    build_system_prompt,
    detect_language,
    format_context,
    format_kg_decision,
    get_abstention_message,
    is_abstention_response,
)
from ai_api.Retrieval.base import SearchHit


def _sample_hit(rank: int = 1, chunk_id: str = "c1") -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        score=0.9123,
        rank=rank,
        content="Dose usuelle : 3000 mg par jour. Maximum 4000 mg/jour sur avis médical.",
        header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | SECTION: Posologie]",
        section_category="posology",
        metadata={
            "brand": "DOLIPRANE",
            "dci": "PARACÉTAMOL",
            "source": "anpp",
        },
    )


class TestRules(unittest.TestCase):
    def test_system_prompt_contains_all_core_rules(self):
        prompt = build_system_prompt()
        self.assertIn("MANDATORY RULES", prompt)
        self.assertIn("STRICT GROUNDING ONLY", prompt)
        self.assertIn("ABSTAIN WHEN UNSUPPORTED", prompt)
        self.assertIn("NO DIAGNOSIS OR PRESCRIBING", prompt)
        for idx in range(1, len(PHARMEAZOR_SYSTEM_RULES) + 1):
            self.assertIn(f"{idx}.", prompt)

    def test_system_prompt_appends_extra_rules(self):
        prompt = build_system_prompt(extra_rules=["Always list pediatric weights separately."])
        self.assertIn("Always list pediatric weights separately.", prompt)

    def test_format_context_includes_metadata_and_content(self):
        ctx = format_context([_sample_hit()])
        self.assertIn("[Source 1] chunk_id=c1", ctx)
        self.assertIn("brand=DOLIPRANE", ctx)
        self.assertIn("dci=PARACÉTAMOL", ctx)
        self.assertIn("source=anpp", ctx)
        self.assertIn("section=posology", ctx)
        self.assertIn("3000 mg par jour", ctx)

    def test_format_context_includes_extra_context_when_provided(self):
        ctx = format_context([_sample_hit()], extra_context="KG Fact: DOLIPRANE -> CONTAINS -> PARACÉTAMOL")
        self.assertIn("ADDITIONAL GROUNDED CONTEXT:", ctx)
        self.assertIn("KG Fact: DOLIPRANE -> CONTAINS -> PARACÉTAMOL", ctx)

    def test_format_kg_decision_formats_facts_conflicts_and_abstention(self):
        decision = {
            "kept": [
                {
                    "subject": "DOLIPRANE",
                    "relation": "HAS_MAX_DOSE",
                    "object": "3g/j",
                    "source_doc": "RCP ANPP",
                    "source_authority": "ANPP_RCP",
                    "description": "Adulte",
                }
            ],
            "conflicts": [
                {
                    "subject": "DOLIPRANE",
                    "relation": "HAS_MAX_DOSE",
                    "candidates": ["3g/j", "4g/j"],
                    "reason": "Two values",
                }
            ],
            "abstained": False,
        }
        rendered = format_kg_decision(decision)
        self.assertIn("KNOWLEDGE GRAPH FACTS:", rendered)
        self.assertIn("[KG 1] DOLIPRANE --HAS_MAX_DOSE--> 3g/j", rendered)
        self.assertIn("KNOWLEDGE GRAPH CONFLICTS DETECTED:", rendered)
        self.assertEqual(
            format_kg_decision({"abstained": True, "reason": "no_entity_resolved"}),
            "KNOWLEDGE GRAPH STATUS: ABSTAINED (no_entity_resolved).",
        )

    def test_format_context_truncates_when_max_chars_set(self):
        ctx = format_context([_sample_hit()], max_chars_per_hit=15)
        self.assertIn("Dose usuelle :...", ctx)

    def test_format_context_empty_hits(self):
        self.assertEqual(format_context([]), "NO CONTEXT PASSAGES RETRIEVED.")

    def test_build_rag_messages_structure(self):
        messages = build_rag_messages("Quelle est la posologie ?", [_sample_hit()])
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["role"], "user")
        self.assertIn("STRICT GROUNDING ONLY", messages[0]["content"])
        self.assertIn("CONTEXT PASSAGES:", messages[1]["content"])
        self.assertIn("USER QUESTION:\nQuelle est la posologie ?", messages[1]["content"])

    def test_build_rag_messages_rejects_empty_question(self):
        with self.assertRaises(ValueError):
            build_rag_messages("   ", [_sample_hit()])

    def test_language_detection_and_abstention_messages(self):
        self.assertEqual(detect_language("Quelle est la dose de Doliprane ?"), "fr")
        self.assertEqual(detect_language("What is the maximum daily dose?"), "en")
        self.assertEqual(detect_language("ما هي الجرعة القصوى للدواء؟"), "ar")

        self.assertEqual(get_abstention_message("Posologie ?"), ABSTENTION_MESSAGES["fr"])
        self.assertEqual(get_abstention_message("What is the dose?"), ABSTENTION_MESSAGES["en"])
        self.assertEqual(get_abstention_message("ما هي الجرعة؟"), ABSTENTION_MESSAGES["ar"])

    def test_is_abstention_response(self):
        self.assertTrue(is_abstention_response(ABSTENTION_MESSAGES["fr"]))
        self.assertTrue(is_abstention_response(ABSTENTION_MESSAGES["en"]))
        self.assertTrue(is_abstention_response(ABSTENTION_MESSAGES["ar"]))
        self.assertTrue(
            is_abstention_response(
                "Le passage fourni ne contient aucune information sur le prix du Doliprane."
            )
        )
        self.assertTrue(
            is_abstention_response(
                "Il ne mentionne aucune information concernant le prix."
            )
        )
        self.assertFalse(
            is_abstention_response("La dose maximale usuelle est de 3000 mg par jour [Source 1].")
        )


if __name__ == "__main__":
    unittest.main()
