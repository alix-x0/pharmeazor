"""
Tests for ai_api.Augmentation.rules — RAG AI clinical grounding rules and prompts.
"""

import unittest

from ai_api.Augmentation.rules import (
    ABSTENTION_MESSAGES,
    PHARMEAZOR_SYSTEM_RULES,
    apply_numeric_verification,
    apply_rag_hit_rules,
    audit_numeric_citations,
    build_rag_messages,
    build_system_prompt,
    detect_language,
    format_context,
    get_abstention_message,
    is_abstention_response,
    verify_numeric_claims,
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


def _document_hit(
    *,
    chunk_id: str,
    rank: int,
    source: str,
    source_doc: str,
    collection_date: str,
    content: str,
    score: float = 0.9,
) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        score=score,
        rank=rank,
        content=content,
        header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | SECTION: Posologie]",
        section_category="posology",
        metadata={
            "brand": "DOLIPRANE",
            "dci": "PARACÉTAMOL",
            "source": source,
            "source_doc": source_doc,
            "dossier": source_doc.split("/", 1)[0],
            "file_name": source_doc.rsplit("/", 1)[-1],
            "collection_date": collection_date,
            "collection_date_precision": "observed",
        },
    )


class TestRAGRules(unittest.TestCase):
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

    def test_apply_rag_hit_rules_ranks_authority_drops_unofficial_and_detects_conflict(self):
        unofficial = SearchHit(
            chunk_id="c0",
            score=0.99,
            rank=1,
            content="Prendre 5000 mg par jour.",
            header="[MÉDICAMENT: DOLIPRANE | SECTION: Posologie]",
            section_category="posology",
            metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "source": "non_officiel"},
        )
        secondary = SearchHit(
            chunk_id="c2",
            score=0.95,
            rank=2,
            content="Dose maximale : 3000 mg par jour.",
            header="[MÉDICAMENT: DOLIPRANE | SECTION: Posologie]",
            section_category="posology",
            metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "source": "pharmnet"},
        )
        official = _sample_hit(rank=3, chunk_id="c1")

        decision = apply_rag_hit_rules([unofficial, secondary, official])

        self.assertFalse(decision["abstained"])
        self.assertEqual([h.chunk_id for h in decision["dropped_hits"]], ["c0"])
        self.assertEqual([h.chunk_id for h in decision["ranked_hits"]], ["c1", "c2"])
        self.assertEqual(len(decision["conflicts"]), 1)
        self.assertEqual(decision["conflicts"][0]["preferred_authority"], "ANPP_RCP")

    def test_verify_numeric_claims_passes_and_flags_unverified_numbers(self):
        hits = [_sample_hit()]
        ok = verify_numeric_claims(
            "La dose usuelle est de 3000 mg par jour, maximum 4000 mg/jour [Source 1].",
            hits,
        )
        self.assertTrue(ok["verified"])
        self.assertEqual(ok["unverified"], [])

        bad = verify_numeric_claims(
            "La dose maximale est de 6000 mg par jour [Source 1].",
            hits,
        )
        self.assertFalse(bad["verified"])
        self.assertIn("6000 mg", bad["unverified"])

    def test_apply_numeric_verification_blocks_unverified_claims(self):
        hits = [_sample_hit()]
        passed = apply_numeric_verification("Dose usuelle : 3000 mg par jour.", hits)
        self.assertTrue(passed["verified"])
        self.assertFalse(passed["blocked"])

        blocked = apply_numeric_verification("Dose maximale : 6000 mg par jour.", hits)
        self.assertFalse(blocked["verified"])
        self.assertTrue(blocked["blocked"])
        self.assertIn("6000 mg", blocked["unverified_claims"])
        self.assertIn("Vérification numérique échouée", blocked["answer"])

    def test_format_context_and_build_rag_messages_include_authority_and_conflicts(self):
        secondary = SearchHit(
            chunk_id="c2",
            score=0.95,
            rank=1,
            content="Dose maximale : 3000 mg par jour.",
            header="[MÉDICAMENT: DOLIPRANE | SECTION: Posologie]",
            section_category="posology",
            metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "source": "pharmnet"},
        )
        official = _sample_hit(rank=2, chunk_id="c1")
        ctx = format_context([official])
        self.assertIn("authority=ANPP_RCP (rank=1)", ctx)

        messages = build_rag_messages("Quelle est la dose maximale ?", [secondary, official])
        self.assertIn("SOURCE AUTHORITY & CONFLICTS:", messages[1]["content"])
        self.assertIn("ANPP_RCP", messages[1]["content"])

    def test_audit_numeric_citations_flags_out_of_range_indices(self):
        audit = audit_numeric_citations("[Source 1] et [Source 4]", 3)
        self.assertTrue(audit["cited"])
        self.assertEqual(audit["valid"], ["1"])
        self.assertEqual(audit["invalid"], ["4"])

    def test_audit_numeric_citations_without_marker_is_not_cited(self):
        audit = audit_numeric_citations("Aucune citation.", 3)
        self.assertFalse(audit["cited"])
        self.assertEqual(audit["citation_count"], 0)

    def test_conflicting_doses_are_resolved_with_sources_dates_and_rule(self):
        official = _document_hit(
            chunk_id="c-anpp",
            rank=2,
            source="anpp",
            source_doc="01_paracetamol/2_2/001_DOLIPRANE.json",
            collection_date="2026-11-10",
            content="Dose maximale : 3000 mg par jour.",
            score=0.80,
        )
        secondary = _document_hit(
            chunk_id="c-pharmnet",
            rank=1,
            source="pharmnet",
            source_doc="01_paracetamol/1_1/009_DOLIPRANE.json",
            collection_date="2025-06-01",
            content="Dose maximale : 4000 mg par jour.",
            score=0.99,
        )

        decision = apply_rag_hit_rules([secondary, official])

        self.assertEqual(len(decision["conflicts"]), 1)
        conflict = decision["conflicts"][0]
        self.assertEqual(conflict["value_a"], "3000 mg")
        self.assertEqual(conflict["value_b"], "4000 mg")
        self.assertEqual(conflict["winner"], "3000 mg")
        self.assertEqual(conflict["rule"], "P1_SOURCE_AUTHORITY")
        self.assertEqual(
            conflict["sources"],
            [
                "01_paracetamol/2_2/001_DOLIPRANE.json",
                "01_paracetamol/1_1/009_DOLIPRANE.json",
            ],
        )
        self.assertEqual(conflict["dates"], ["2026-11-10", "2025-06-01"])
        self.assertEqual(len(decision["versions"]), 2)

    def test_agreeing_sources_produce_no_conflict(self):
        first = _document_hit(
            chunk_id="c-anpp",
            rank=1,
            source="anpp",
            source_doc="01_paracetamol/2_2/001_DOLIPRANE.json",
            collection_date="2026-11-10",
            content="Dose maximale : 3000 mg par jour.",
        )
        second = _document_hit(
            chunk_id="c-bdpm",
            rank=2,
            source="bdpm",
            source_doc="01_paracetamol/1_1/009_DOLIPRANE.json",
            collection_date="2025-06-01",
            content="Dose maximale : 3000 mg par jour.",
        )

        decision = apply_rag_hit_rules([first, second])

        self.assertEqual(decision["conflicts"], [])
        self.assertEqual(len(decision["versions"]), 2)

    def test_two_collection_dates_for_same_document_return_two_versions(self):
        first = _document_hit(
            chunk_id="c-old",
            rank=1,
            source="anpp",
            source_doc="01_paracetamol/2_2/001_DOLIPRANE.json",
            collection_date="2025-06-01",
            content="Dose maximale : 3000 mg par jour.",
        )
        second = _document_hit(
            chunk_id="c-new",
            rank=2,
            source="anpp",
            source_doc="01_paracetamol/2_2/001_DOLIPRANE.json",
            collection_date="2026-11-10",
            content="Dose maximale : 3000 mg par jour.",
        )

        decision = apply_rag_hit_rules([first, second])

        self.assertEqual(decision["conflicts"], [])
        self.assertEqual(
            [version["collection_date"] for version in decision["versions"]],
            ["2025-06-01", "2026-11-10"],
        )
        self.assertEqual(
            len({version["version_id"] for version in decision["versions"]}), 2
        )

    def test_greeting_detection_handles_multilingual_small_talk_without_clinical_false_positives(self):
        from ai_api.Augmentation.rules import get_greeting_response, is_conversational_greeting

        for msg in ("hi", "Hello!", "bonjour", "Salut ça va ?", "salam", "merci beaucoup", "مرحبا"):
            self.assertTrue(is_conversational_greeting(msg), f"Expected greeting for {msg!r}")

        for msg in (
            "hi what is the dose of doliprane",
            "bonjour quelle est la posologie du doliprane ?",
            "doliprane",
            "",
        ):
            self.assertFalse(is_conversational_greeting(msg), f"Unexpected greeting for {msg!r}")

        self.assertIn("Pharmeazor AI", get_greeting_response("hi"))
        self.assertIn("Bonjour", get_greeting_response("bonjour"))
        self.assertIn("مرحباً", get_greeting_response("مرحبا"))


if __name__ == "__main__":
    unittest.main()
