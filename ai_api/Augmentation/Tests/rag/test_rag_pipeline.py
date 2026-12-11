"""
Tests for ai_api.Augmentation.rag_pipeline — connecting Keyword (BM25),
Semantic (Dense), and Hybrid (RRF) retrieval to gpt-oss-120b under RAG rules.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from ai_api.Augmentation.rag_pipeline import (
    AugmentedRAG,
    RAGAnswer,
    normalize_mode,
)
from ai_api.Generation.llm_client import GroqOSSClient, LLMConfig
from ai_api.Retrieval.Keyword_Search.bm25_retrieval import BM25Retriever
from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.vector_search.chunking import DrugChunk


class _StubRetriever(BaseRetriever):
    def __init__(self, name: str, hits: list[SearchHit]):
        self._name = name
        self._hits = hits
        self.queries: list[SearchQuery] = []

    @property
    def name(self) -> str:
        return self._name

    def search(self, query: SearchQuery) -> list[SearchHit]:
        self.queries.append(query)
        return list(self._hits[: query.limit])


def _hit(chunk_id: str, score: float, rank: int, content: str, brand: str = "DOLIPRANE") -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        score=score,
        rank=rank,
        content=content,
        header=f"[MÉDICAMENT: {brand} | DCI: PARACÉTAMOL]",
        section_category="posology",
        metadata={"brand": brand, "dci": "PARACÉTAMOL", "source": "anpp"},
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
        header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL]",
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


def _mock_llm(answer_text: str) -> tuple[GroqOSSClient, MagicMock]:
    sdk = MagicMock()
    sdk.chat.completions.create.return_value = SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[SimpleNamespace(message=SimpleNamespace(content=answer_text))],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=30, total_tokens=130),
    )
    client = GroqOSSClient(
        config=LLMConfig(api_key="test-key", model="openai/gpt-oss-120b", temperature=0.0),
        client=sdk,
    )
    return client, sdk


class TestAugmentedRAG(unittest.TestCase):
    def setUp(self):
        self.kw_hits = [
            _hit("kw-1", 8.5, 1, "Dose usuelle 3000 mg/jour."),
            _hit("shared-1", 6.0, 2, "Maximum 4000 mg/jour sur avis médical si poids >= 50 kg."),
        ]
        self.sem_hits = [
            _hit("shared-1", 0.92, 1, "Maximum 4000 mg/jour sur avis médical si poids >= 50 kg."),
            _hit("sem-2", 0.85, 2, "Intervalle minimum de 4 heures entre deux prises."),
        ]
        self.keyword = _StubRetriever("bm25", self.kw_hits)
        self.semantic = _StubRetriever("dense", self.sem_hits)
        self.llm_client, self.sdk = _mock_llm(
            "La dose maximale usuelle est 3000 mg/j et 4000 mg/j sur avis médical [Source 1]."
        )
        self.rag = AugmentedRAG(
            keyword_retriever=self.keyword,
            semantic_retriever=self.semantic,
            llm_client=self.llm_client,
        )

    def test_normalize_mode_and_available_modes(self):
        self.assertEqual(normalize_mode("bm25"), "keyword")
        self.assertEqual(normalize_mode("dense"), "semantic")
        self.assertEqual(normalize_mode("hybrid_rrf"), "hybrid")
        self.assertEqual(self.rag.available_modes(), ["keyword", "semantic", "hybrid"])
        with self.assertRaises(ValueError):
            normalize_mode("invalid_mode")

    def test_auto_builds_hybrid_rrf_retriever(self):
        self.assertIsNotNone(self.rag.hybrid_retriever)
        self.assertEqual(self.rag.hybrid_retriever.name, "hybrid_rrf")

    def test_answer_keyword_mode_routes_to_bm25_and_applies_rules(self):
        res = self.rag.answer(
            "Quelle est la dose maximale de Doliprane ?",
            mode="keyword",
            limit=2,
            filter_dci="PARACÉTAMOL",
        )

        self.assertIsInstance(res, RAGAnswer)
        self.assertEqual(res.mode, "keyword")
        self.assertEqual(res.retriever_name, "bm25")
        self.assertEqual(res.model, "openai/gpt-oss-120b")
        self.assertFalse(res.abstained)
        self.assertEqual([h.chunk_id for h in res.hits], ["kw-1", "shared-1"])
        self.assertEqual(self.keyword.queries[0].filter_dci, "PARACÉTAMOL")
        self.assertEqual(len(self.semantic.queries), 0)

        sent_messages = self.sdk.chat.completions.create.call_args.kwargs["messages"]
        self.assertIn("STRICT GROUNDING ONLY", sent_messages[0]["content"])
        self.assertIn("ABSTAIN WHEN UNSUPPORTED", sent_messages[0]["content"])
        self.assertIn("[Source 1] chunk_id=kw-1", sent_messages[1]["content"])

    def test_answer_semantic_mode_routes_to_dense(self):
        res = self.rag.answer("Maximum dose for Doliprane?", mode="semantic", limit=2)

        self.assertEqual(res.mode, "semantic")
        self.assertEqual(res.retriever_name, "dense")
        self.assertEqual([h.chunk_id for h in res.hits], ["shared-1", "sem-2"])
        self.assertEqual(len(self.keyword.queries), 0)
        self.assertEqual(len(self.semantic.queries), 1)

    def test_answer_hybrid_mode_fuses_keyword_and_semantic(self):
        res = self.rag.answer("Posologie Doliprane 1000 mg", mode="hybrid", limit=3)

        self.assertEqual(res.mode, "hybrid")
        self.assertEqual(res.retriever_name, "hybrid_rrf")
        self.assertEqual(res.hits[0].chunk_id, "shared-1")
        self.assertEqual(len(self.keyword.queries), 1)
        self.assertEqual(len(self.semantic.queries), 1)

    def test_real_bm25_and_rrf_integration(self):
        chunks = [
            DrugChunk(
                chunk_id="c-doliprane",
                text="[DOLIPRANE | PARACÉTAMOL]\n\nDose maximale usuelle 3000 mg par jour.",
                content="Dose maximale usuelle 3000 mg par jour.",
                header="[DOLIPRANE | PARACÉTAMOL]",
                metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "source": "anpp", "section_category": "posology"},
            ),
            DrugChunk(
                chunk_id="c-ibuprofen",
                text="[NUROFEN | IBUPROFENE]\n\nContre-indiqué au 6ème mois de grossesse.",
                content="Contre-indiqué au 6ème mois de grossesse.",
                header="[NUROFEN | IBUPROFENE]",
                metadata={"brand": "NUROFEN", "dci": "IBUPROFENE", "source": "bdpm", "section_category": "contraindications"},
            ),
        ]
        bm25 = BM25Retriever()
        bm25.index(chunks)
        dense = _StubRetriever("dense", [_hit("c-doliprane", 0.95, 1, "Dose maximale usuelle 3000 mg par jour.")])
        rag = AugmentedRAG(
            keyword_retriever=bm25,
            semantic_retriever=dense,
            llm_client=self.llm_client,
        )

        res = rag.answer("dose maximale doliprane 3000 mg", mode="hybrid", limit=2)
        self.assertEqual(res.hits[0].chunk_id, "c-doliprane")
        self.assertFalse(res.abstained)

    def test_abstains_without_calling_llm_when_no_hits_retrieved(self):
        empty_rag = AugmentedRAG(
            keyword_retriever=_StubRetriever("bm25", []),
            llm_client=self.llm_client,
            default_mode="keyword",
        )

        res = empty_rag.answer("Quel est le prix en pharmacie en Algérie ?")

        self.assertTrue(res.abstained)
        self.assertEqual(res.hits, [])
        self.assertEqual(res.sources, [])
        self.assertIn("ne dispose pas d'informations suffisantes", res.answer)
        self.sdk.chat.completions.create.assert_not_called()

    def test_min_score_filters_low_scoring_hits_and_abstains(self):
        low_rag = AugmentedRAG(
            semantic_retriever=_StubRetriever("dense", [_hit("c1", 0.20, 1, "Weak match")]),
            llm_client=self.llm_client,
            default_mode="semantic",
            min_score=0.50,
        )

        res = low_rag.answer("What is the pediatric dose?")

        self.assertTrue(res.abstained)
        self.assertEqual(res.hits, [])
        self.sdk.chat.completions.create.assert_not_called()

    def test_detects_llm_abstention_when_context_is_insufficient(self):
        llm_client, _ = _mock_llm(
            "I do not have enough information in the retrieved documents to answer about a 1-month-old infant."
        )
        rag = AugmentedRAG(
            keyword_retriever=self.keyword,
            llm_client=llm_client,
            default_mode="keyword",
        )

        res = rag.answer("What is the dose for a 1-month-old infant?")

        self.assertTrue(res.abstained)
        self.assertGreater(len(res.hits), 0)

    def test_compare_modes_runs_all_configured_modes(self):
        comparison = self.rag.compare_modes("Posologie Doliprane", limit=2)
        self.assertEqual(set(comparison.keys()), {"keyword", "semantic", "hybrid"})
        self.assertEqual(comparison["keyword"].retriever_name, "bm25")
        self.assertEqual(comparison["semantic"].retriever_name, "dense")
        self.assertEqual(comparison["hybrid"].retriever_name, "hybrid_rrf")

    def test_unconfigured_mode_raises_value_error(self):
        kw_only = AugmentedRAG(
            keyword_retriever=self.keyword,
            llm_client=self.llm_client,
            default_mode="keyword",
        )
        with self.assertRaises(ValueError):
            kw_only.answer("test", mode="hybrid")

    def test_rag_answer_payload_exposes_versions_and_conflicts(self):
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
        llm_client, _ = _mock_llm(
            "La dose maximale retenue est 3000 mg par jour [Source 1]."
        )
        rag = AugmentedRAG(
            keyword_retriever=_StubRetriever("bm25", [secondary, official]),
            llm_client=llm_client,
            default_mode="keyword",
        )

        payload = rag.answer("Quelle est la dose maximale ?").to_dict()

        self.assertEqual(len(payload["versions"]), 2)
        self.assertEqual(len(payload["conflicts"]), 1)
        conflict = payload["conflicts"][0]
        self.assertEqual(conflict["winner"], "3000 mg")
        self.assertEqual(conflict["rule"], "P1_SOURCE_AUTHORITY")
        self.assertEqual(
            conflict["dates"],
            ["2026-11-10", "2025-06-01"],
        )
        self.assertIn("Divergences entre sources", payload["answer"])
        self.assertIn("P1_SOURCE_AUTHORITY", payload["answer"])

    def test_greeting_returns_no_sources_and_skips_retrieval(self):
        for greeting in ("hi", "bonjour", "salut", "merci", "مرحبا"):
            res = self.rag.answer(greeting, mode="hybrid")
            self.assertFalse(res.abstained)
            self.assertEqual(res.hits, [])
            self.assertEqual(res.sources, [])
            self.assertIn("Pharmeazor AI", res.answer)
        self.assertEqual(len(self.keyword.queries), 0)
        self.assertEqual(len(self.semantic.queries), 0)
        self.sdk.chat.completions.create.assert_not_called()

    def test_abstention_clears_sources_even_when_hits_were_retrieved(self):
        llm_client, _ = _mock_llm(
            "I do not have enough information in the retrieved documents to answer."
        )
        rag = AugmentedRAG(
            keyword_retriever=self.keyword,
            llm_client=llm_client,
            default_mode="keyword",
        )
        res = rag.answer("What is the price of Doliprane?")
        self.assertTrue(res.abstained)
        self.assertGreater(len(res.hits), 0)
        self.assertEqual(res.sources, [])


if __name__ == "__main__":
    unittest.main()
