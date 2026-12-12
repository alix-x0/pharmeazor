from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List
import unittest

from ai_api.Augmentation.inference_rules import (
    DEFAULT_SOURCE_PRIORITY_ORDER,
    apply_rules,
)
from ai_api.Augmentation.rag_pipeline import AugmentedRAG
from ai_api.Augmentation.rules import (
    apply_numeric_verification,
    apply_rag_hit_rules,
)
from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery


class _StubRetriever(BaseRetriever):
    """In-memory stub retriever that serves hits filtered by `filter_source`."""

    def __init__(self, hits: List[SearchHit]):
        self._hits = hits
        self.queries_seen: List[SearchQuery] = []

    @property
    def name(self) -> str:
        return "stub"

    def search(self, query: SearchQuery) -> List[SearchHit]:
        self.queries_seen.append(query)
        if query.filter_source is None:
            return list(self._hits)[: query.limit]
        target = query.filter_source.casefold()
        matched = [
            h
            for h in self._hits
            if str((h.metadata or {}).get("source", "")).casefold() == target
        ]
        return matched[: query.limit]


@dataclass
class _StubLLMResponse:
    content: str
    model: str = "stub-model"
    usage: Dict[str, int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.usage is None:
            self.usage = {"total_tokens": 10}


class _StubLLMClient:
    def __init__(self, answer_text: str):
        self.answer_text = answer_text
        self.config = type("Cfg", (), {"model": "stub-model"})()

    def generate(self, messages, temperature=None, max_tokens=None):
        return _StubLLMResponse(content=self.answer_text)


def _make_hit(
    chunk_id: str,
    source: str,
    content: str,
    *,
    dci: str = "paracetamol",
    brand: str = "Doliprane 500 mg comprime",
    section: str = "posology",
    score: float = 0.9,
    collection_date: str = "2025-05-01",
) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        score=score,
        rank=1,
        content=content,
        header=f"{brand} | {section}",
        section_category=section,
        metadata={
            "source": source,
            "dci": dci,
            "brand": brand,
            "collection_date": collection_date,
        },
    )


class SourcePriorityAndFallbackTests(unittest.TestCase):
    def test_source_1_contains_answer_skips_lower_priority(self) -> None:
        hit_anpp = _make_hit("c1", "anpp", "Adult max dose is 4000 mg/day.")
        hit_bdpm = _make_hit("c2", "bdpm", "Adult max dose is 3000 mg/day.")
        retriever = _StubRetriever([hit_anpp, hit_bdpm])
        rag = AugmentedRAG(
            keyword_retriever=retriever,
            llm_client=_StubLLMClient("Max dose is 4000 mg/day [Source 1]."),
            default_mode="keyword",
            source_priority_order=("anpp", "bdpm", "pharmnet"),
        )

        result = rag.answer("What is the max dose of paracetamol?")

        self.assertFalse(result.abstained)
        self.assertEqual([h.chunk_id for h in result.hits], ["c1"])
        self.assertEqual(result.source_selection["selected_source"], "anpp")
        self.assertFalse(result.source_selection["fallback_used"])
        skipped_reasons = {
            item["source"]: item["reason"]
            for item in result.source_selection["skipped_sources"]
        }
        self.assertEqual(skipped_reasons["bdpm"], "lower_priority_than_selected")
        self.assertEqual(skipped_reasons["pharmnet"], "lower_priority_than_selected")
        self.assertTrue(result.numeric_verification["verified"])
        self.assertFalse(result.numeric_verification["blocked"])

    def test_source_1_missing_falls_back_to_source_2(self) -> None:
        hit_bdpm = _make_hit("c2", "bdpm", "Recommended dose is 500 mg every 6 hours.")
        retriever = _StubRetriever([hit_bdpm])
        rag = AugmentedRAG(
            keyword_retriever=retriever,
            llm_client=_StubLLMClient("Dose is 500 mg every 6 hours [Source 1]."),
            default_mode="keyword",
            source_priority_order=("anpp", "bdpm", "pharmnet"),
        )

        result = rag.answer("What is the dose of paracetamol?")

        self.assertFalse(result.abstained)
        self.assertEqual([h.chunk_id for h in result.hits], ["c2"])
        self.assertEqual(result.source_selection["selected_source"], "bdpm")
        self.assertTrue(result.source_selection["fallback_used"])
        skipped_reasons = {
            item["source"]: item["reason"]
            for item in result.source_selection["skipped_sources"]
        }
        self.assertEqual(skipped_reasons["anpp"], "missing_or_unsupported")
        self.assertEqual(skipped_reasons["pharmnet"], "lower_priority_than_selected")
        self.assertTrue(result.numeric_verification["verified"])

    def test_source_1_and_source_2_conflict_applies_priority_and_preserves_provenance(self) -> None:
        hit_anpp = _make_hit("c1", "anpp", "Max daily dose is 4000 mg.")
        hit_pharmnet = _make_hit("c2", "pharmnet", "Max daily dose is 3000 mg.")
        decision = apply_rag_hit_rules([hit_pharmnet, hit_anpp])

        self.assertEqual(len(decision["conflicts"]), 1)
        conflict = decision["conflicts"][0]
        self.assertEqual(conflict["winner"], "4000 mg")
        self.assertEqual(conflict["rule"], "P1_SOURCE_AUTHORITY")
        self.assertEqual(conflict["preferred_source"], "anpp")
        self.assertEqual(len(conflict["sources_detail"]), 2)

        hit_bdpm = _make_hit("c3", "bdpm", "Max daily dose is 4000 mg.", score=0.9, collection_date="2025-05-01")
        hit_dailymed = _make_hit("c4", "dailymed", "Max daily dose is 3000 mg.", score=0.9, collection_date="2025-05-01")
        tie_decision = apply_rag_hit_rules([hit_bdpm, hit_dailymed])
        self.assertEqual(len(tie_decision["conflicts"]), 1)
        self.assertIsNone(tie_decision["conflicts"][0]["winner"])
        self.assertEqual(tie_decision["conflicts"][0]["rule"], "P5_UNRESOLVED")

    def test_different_formulations_never_mixed_as_conflict(self) -> None:
        tablet = _make_hit(
            "c1",
            "anpp",
            "Oral adult dose is 500 mg.",
            brand="Doliprane 500 mg comprime",
        )
        iv = _make_hit(
            "c2",
            "bdpm",
            "IV infusion dose is 1000 mg.",
            brand="Perfalgan 1000 mg solution injectable",
        )
        decision = apply_rag_hit_rules([tablet, iv])
        self.assertEqual(decision["conflicts"], [])

    def test_no_source_supports_fact_abstains(self) -> None:
        retriever = _StubRetriever([])
        rag = AugmentedRAG(
            keyword_retriever=retriever,
            llm_client=_StubLLMClient("Should not be called"),
            default_mode="keyword",
            source_priority_order=DEFAULT_SOURCE_PRIORITY_ORDER,
        )

        result = rag.answer("What is the dose of unknown_drug_xyz?")
        self.assertTrue(result.abstained)
        self.assertEqual(result.hits, [])

    def test_numeric_verification_blocks_unmatched_dosage(self) -> None:
        hit_anpp = _make_hit("c1", "anpp", "Max daily dose is 4000 mg.")
        retriever = _StubRetriever([hit_anpp])
        rag = AugmentedRAG(
            keyword_retriever=retriever,
            llm_client=_StubLLMClient("Max daily dose is 6000 mg [Source 1]."),
            default_mode="keyword",
            source_priority_order=("anpp", "bdpm"),
        )

        result = rag.answer("What is the max dose of paracetamol?")
        self.assertTrue(result.numeric_verification["blocked"])
        self.assertFalse(result.numeric_verification["verified"])
        self.assertIn("6000 mg", result.numeric_verification["unverified_claims"])

    def test_kg_dosage_forms_not_flagged_as_conflict_and_source_citations_verified(self) -> None:
        rows = [
            {
                "start_name": "PARACETAMOL",
                "start_type": "ACTIVE_INGREDIENT",
                "r1_type": "HAS_DOSAGE_FORM",
                "r1_props": {
                    "source_doc": "01_paracetamol/2_2/001_ROSADOL.json",
                    "source_authority": "NOMENCLATURE_OFFICIELLE",
                    "collection_date": "2026-08-25T17:25:40.935451+00:00",
                },
                "mid_name": "500mg comprime b/20",
                "mid_type": "DOSAGE_FORM",
            },
            {
                "start_name": "PARACETAMOL",
                "start_type": "ACTIVE_INGREDIENT",
                "r1_type": "HAS_DOSAGE_FORM",
                "r1_props": {
                    "source_doc": "01_paracetamol/2_2/190_ROSADOL.json",
                    "source_authority": "NOMENCLATURE_OFFICIELLE",
                    "collection_date": "2026-08-25T17:25:40.935451+00:00",
                },
                "mid_name": "1000mg comprime b/10",
                "mid_type": "DOSAGE_FORM",
            },
        ]
        entities = [{"id": "PARACETAMOL", "name": "PARACETAMOL", "entity_type": "ACTIVE_INGREDIENT"}]
        res = apply_rules(rows, entities)
        self.assertEqual(res["conflicts"], [])

        answer = (
            "Paracetamol is used for pain and fever "
            "[SOURCE: 01_paracetamol/1_1/009_DOLIPRANE 2,4%.json]."
        )
        evidence = [{"source_doc": "01_paracetamol/1_1/009_DOLIPRANE 2,4%.json", "object": "pain"}]
        check = apply_numeric_verification(answer, evidence, language="en")
        self.assertTrue(check["verified"])
        self.assertFalse(check["blocked"])


if __name__ == "__main__":
    unittest.main()

