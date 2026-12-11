import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.Hybrid_Search.rrf_fusion import RRFFusion
from ai_api.Retrieval.Keyword_Search.bm25_retrieval import BM25Config, BM25Retriever
from ai_api.Retrieval.vector_search.chunking import DrugChunk


class _StubRetriever(BaseRetriever):
    def __init__(self, retriever_name: str, hits: list[SearchHit]):
        self._name = retriever_name
        self._hits = hits
        self.last_query: SearchQuery | None = None

    @property
    def name(self) -> str:
        return self._name

    def search(self, query: SearchQuery) -> list[SearchHit]:
        self.last_query = query
        return self._hits[: query.limit]


def _hit(chunk_id: str, rank: int, score: float = 0.9, category: str = "posology") -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        score=score,
        rank=rank,
        content=f"content for {chunk_id}",
        header=f"[{chunk_id}]",
        section_category=category,
        metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "source": "anpp"},
    )


def _doc_hit(
    chunk_id: str,
    rank: int,
    file_name: str,
    dossier: str = "01_paracetamol",
) -> SearchHit:
    hit = _hit(chunk_id, rank)
    hit.metadata.update({"dossier": dossier, "file_name": file_name})
    return hit


class TestRRFFusion(unittest.TestCase):
    def test_requires_at_least_two_retrievers(self):
        with self.assertRaises(ValueError):
            RRFFusion([_StubRetriever("only_one", [])])

    def test_validates_weights_length_and_sign(self):
        r1 = _StubRetriever("dense", [])
        r2 = _StubRetriever("bm25", [])
        with self.assertRaises(ValueError):
            RRFFusion([r1, r2], weights=[1.0])
        with self.assertRaises(ValueError):
            RRFFusion([r1, r2], weights=[1.0, -0.5])

    def test_fuses_ranks_and_prefers_shared_hits(self):
        dense = _StubRetriever(
            "dense",
            [_hit("c1", rank=1), _hit("c2", rank=2), _hit("c3", rank=3)],
        )
        bm25 = _StubRetriever(
            "bm25",
            [_hit("c2", rank=1), _hit("c4", rank=2), _hit("c1", rank=3)],
        )

        hybrid = RRFFusion([dense, bm25], k=60, candidate_multiplier=3)
        hits = hybrid.search(SearchQuery(text="doliprane 1000 mg", limit=3))

        self.assertEqual(hybrid.name, "hybrid_rrf")
        self.assertEqual(dense.last_query.limit, 9)
        self.assertEqual(bm25.last_query.limit, 9)
        # c1 and c2 both appear at rank 1 and 2/3 -> c2 (rank 2 + rank 1) > c1 (rank 1 + rank 3).
        # c4 is only in BM25 but at rank 2 (1/62), which is above c3 at dense rank 3 (1/63).
        self.assertEqual([h.chunk_id for h in hits], ["c2", "c1", "c4"])
        self.assertEqual([h.rank for h in hits], [1, 2, 3])

    def test_weights_control_fusion_preference(self):
        dense = _StubRetriever("dense", [_hit("dense_top", rank=1)])
        bm25 = _StubRetriever("bm25", [_hit("bm25_top", rank=1)])

        bm25_heavy = RRFFusion([dense, bm25], k=60, weights=[0.2, 1.5])
        hits = bm25_heavy.search(SearchQuery(text="test", limit=2))
        self.assertEqual([h.chunk_id for h in hits], ["bm25_top", "dense_top"])

    def test_document_aggregation_returns_one_chunk_per_source_file(self):
        dense = _StubRetriever(
            "dense",
            [
                _doc_hit("a1", 1, "001_DOLIPRANE.json"),
                _doc_hit("a2", 2, "001_DOLIPRANE.json"),
                _doc_hit("b1", 3, "002_PANADOL.json"),
            ],
        )
        bm25 = _StubRetriever(
            "bm25",
            [
                _doc_hit("a3", 1, "001_DOLIPRANE.json"),
                _doc_hit("b2", 2, "002_PANADOL.json"),
            ],
        )

        hybrid = RRFFusion(
            [dense, bm25],
            k=5,
            weights=[2.0, 1.0],
            candidate_multiplier=4,
            aggregate_by="document",
        )
        hits = hybrid.search(SearchQuery(text="doliprane", limit=2))

        self.assertEqual(len(hits), 2)
        keys = [h.metadata["fusion_document_key"] for h in hits]
        self.assertEqual(keys, ["01_paracetamol/001_DOLIPRANE.json", "01_paracetamol/002_PANADOL.json"])
        # Within one list, a duplicate document never contributes twice.
        self.assertEqual(hits[0].chunk_id, "a1")

    def test_candidate_limit_override_controls_retriever_pool(self):
        dense = _StubRetriever("dense", [_hit(f"d{i}", rank=i) for i in range(1, 6)])
        bm25 = _StubRetriever("bm25", [_hit(f"b{i}", rank=i) for i in range(1, 6)])

        hybrid = RRFFusion(
            [dense, bm25],
            candidate_multiplier=3,
            candidate_limit=12,
            aggregate_by="chunk",
        )
        hybrid.search(SearchQuery(text="test", limit=3))
        self.assertEqual(dense.last_query.limit, 12)
        self.assertEqual(bm25.last_query.limit, 12)

    def test_bm25_persistence_roundtrip(self):
        chunks = [
            DrugChunk(
                chunk_id="c1",
                text="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL]\n\nPosologie 3000 mg par jour.",
                content="Posologie 3000 mg par jour.",
                header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL]",
                metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "section_category": "posology", "source": "anpp"},
            ),
            DrugChunk(
                chunk_id="c2",
                text="[MÉDICAMENT: ADVIL | DCI: IBUPROFÈNE]\n\nContre-indications ulcère.",
                content="Contre-indications ulcère.",
                header="[MÉDICAMENT: ADVIL | DCI: IBUPROFÈNE]",
                metadata={"brand": "ADVIL", "dci": "IBUPROFÈNE", "section_category": "contraindications", "source": "anpp"},
            ),
        ]
        bm25 = BM25Retriever(config=BM25Config(k1=1.4, b=0.7))
        bm25.index(chunks)

        with tempfile.TemporaryDirectory() as tmpdir:
            bm25.save(tmpdir)
            loaded = BM25Retriever.load(tmpdir)
            self.assertEqual(loaded.k1, 1.4)
            self.assertEqual(loaded.b, 0.7)
            hits = loaded.search(SearchQuery(text="DOLIPRANE 3000 mg", limit=2))
            self.assertEqual(hits[0].chunk_id, "c1")


if __name__ == "__main__":
    unittest.main()
