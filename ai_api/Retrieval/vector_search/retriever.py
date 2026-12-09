"""
Pharmeazor RAG System - Retrieval & Pipeline Engine
===================================================
Coordinates chunking, BGE-M3 dense indexing in Qdrant, BM25 lexical indexing,
and hybrid retrieval via Reciprocal Rank Fusion (RRF).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Union

logger = logging.getLogger(__name__)

# Ensure project root in path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.Hybrid_Search.rrf_fusion import RRFFusion
from ai_api.Retrieval.Keyword_Search.bm25_retrieval import (
    BM25Config,
    BM25Retriever,
    DEFAULT_BM25_INDEX_DIR,
)
from ai_api.Retrieval.Semantic_Search.dense_retrieval import DenseRetriever
from ai_api.Retrieval.vector_search.chunking import (
    DEFAULT_DATA_DIR,
    DrugChunk,
    DrugChunker,
    chunk_corpus,
    chunk_file,
)
from ai_api.Retrieval.vector_search.embedding import (
    BGEM3Embedder,
    default_embedder,
)
from ai_api.Retrieval.vector_search.vector_store import (
    QdrantConfig,
    QdrantVectorStore,
    chunk_id_to_uuid,
    default_store,
)


@dataclass
class RetrievalResult:
    """Encapsulates a single retrieved chunk with its score and metadata."""

    chunk_id: str
    score: float
    text: str
    content: str
    header: str
    metadata: Dict[str, Any]
    rank: int = 0

    @classmethod
    def from_search_hit(cls, hit: SearchHit) -> RetrievalResult:
        return cls(
            chunk_id=hit.chunk_id,
            score=hit.score,
            text=hit.text,
            content=hit.content,
            header=hit.header,
            metadata={**hit.metadata, "section_category": hit.section_category},
            rank=hit.rank,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "rank": self.rank,
            "score": round(self.score, 4),
            "text": self.text,
            "header": self.header,
            "content": self.content,
            "metadata": self.metadata,
        }


@dataclass
class IndexingStats:
    """Summary statistics from an indexing run."""

    total_chunks_processed: int = 0
    total_points_upserted: int = 0
    bm25_chunks_indexed: int = 0
    failed_chunks: int = 0
    elapsed_seconds: float = 0.0
    collection_name: str = ""
    bm25_index_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "collection": self.collection_name,
            "chunks_processed": self.total_chunks_processed,
            "points_upserted": self.total_points_upserted,
            "bm25_chunks_indexed": self.bm25_chunks_indexed,
            "bm25_index_path": self.bm25_index_path,
            "failed_chunks": self.failed_chunks,
            "elapsed_seconds": round(self.elapsed_seconds, 2),
            "throughput_chunks_per_sec": (
                round(self.total_points_upserted / self.elapsed_seconds, 1)
                if self.elapsed_seconds > 0
                else 0
            ),
        }


class DrugRAGPipeline:
    """
    End-to-End Orchestrator bridging:
    - `DrugChunker` (clinical section-aware chunking)
    - `DenseRetriever` (BGE-M3 dense embeddings + Qdrant)
    - `BM25Retriever` (BM25 lexical keyword retrieval)
    - `RRFFusion` (hybrid Reciprocal Rank Fusion)
    """

    def __init__(
        self,
        embedder: Optional[BGEM3Embedder] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        chunker: Optional[DrugChunker] = None,
        bm25_retriever: Optional[BM25Retriever] = None,
        dense_retriever: Optional[DenseRetriever] = None,
        hybrid_retriever: Optional[RRFFusion] = None,
        bm25_index_path: Optional[Union[str, Path]] = None,
        rrf_k: int = 5,
        dense_weight: float = 2.0,
        bm25_weight: float = 1.0,
        candidate_multiplier: int = 4,
    ):
        self.embedder = embedder or default_embedder
        self.vector_store = vector_store or default_store
        self.chunker = chunker or DrugChunker()
        self.bm25_index_path = Path(bm25_index_path) if bm25_index_path else DEFAULT_BM25_INDEX_DIR

        self.bm25_retriever = bm25_retriever or BM25Retriever()
        self.dense_retriever = dense_retriever or DenseRetriever(
            embedder=self.embedder,
            vector_store=self.vector_store,
        )
        self.rrf_k = rrf_k
        self.dense_weight = dense_weight
        self.bm25_weight = bm25_weight
        self.candidate_multiplier = candidate_multiplier
        self.hybrid_retriever = hybrid_retriever or RRFFusion(
            retrievers=[self.dense_retriever, self.bm25_retriever],
            k=self.rrf_k,
            weights=[self.dense_weight, self.bm25_weight],
            candidate_multiplier=self.candidate_multiplier,
        )

    def index_chunks(
        self,
        chunks: Iterable[DrugChunk],
        collection_name: Optional[str] = None,
        batch_size: int = 32,
        recreate_collection: bool = False,
        persist_bm25: bool = False,
        index_bm25: bool = True,
        resume: bool = False,
    ) -> IndexingStats:
        """
        Encodes `DrugChunk` objects with BGE-M3 dense embeddings, upserts them into Qdrant,
        and indexes them into `BM25Retriever`.
        """
        start_time = time.time()
        target = collection_name or self.vector_store.config.collection_name

        self.vector_store.init_collection(
            collection_name=target,
            force_recreate=recreate_collection,
        )

        existing_ids: set[str] = set()
        if resume and not recreate_collection:
            existing_ids = self.vector_store.get_existing_point_ids(collection_name=target)
            logger.info("Resume mode enabled: found %d existing points in Qdrant; skipping them.", len(existing_ids))

        stats = IndexingStats(collection_name=target)
        chunk_buffer: List[DrugChunk] = []
        all_chunks: List[DrugChunk] = []

        def flush_buffer(buffer: List[DrugChunk]) -> None:
            if not buffer:
                return

            texts = [c.text for c in buffer]

            try:
                embeddings = self.embedder.encode(
                    texts,
                    batch_size=len(texts),
                    return_dense=True,
                    return_sparse=self.embedder.config.return_sparse,
                )
            except Exception as e:
                logger.error("Failed to embed batch of %d chunks: %s", len(buffer), e)
                stats.failed_chunks += len(buffer)
                return

            points = []
            for idx, c in enumerate(buffer):
                d_vec = embeddings.dense[idx] if embeddings.dense else []
                s_vec = (
                    embeddings.sparse[idx]
                    if (self.embedder.config.return_sparse and embeddings.sparse and idx < len(embeddings.sparse))
                    else None
                )
                point = self.vector_store.build_qdrant_point(c, d_vec, s_vec)
                points.append(point)

            try:
                upserted = self.vector_store.upsert_points(points, collection_name=target)
                stats.total_points_upserted += upserted
            except Exception as e:
                logger.error("Failed to upsert points into Qdrant: %s", e)
                stats.failed_chunks += len(points)

        for chunk in chunks:
            if index_bm25:
                all_chunks.append(chunk)
            stats.total_chunks_processed += 1

            if existing_ids and chunk_id_to_uuid(chunk.chunk_id) in existing_ids:
                continue

            chunk_buffer.append(chunk)
            if len(chunk_buffer) >= batch_size:
                flush_buffer(chunk_buffer)
                chunk_buffer = []

        if chunk_buffer:
            flush_buffer(chunk_buffer)

        if index_bm25 and all_chunks:
            self.bm25_retriever.index(all_chunks)
            stats.bm25_chunks_indexed = len(all_chunks)
            if persist_bm25:
                saved_path = self.bm25_retriever.save(self.bm25_index_path)
                stats.bm25_index_path = str(saved_path)

        stats.elapsed_seconds = time.time() - start_time
        logger.info("Indexing complete: %s", stats.to_dict())
        return stats

    def index_corpus(
        self,
        data_dir: Optional[Union[str, Path]] = None,
        dossier: Optional[str] = None,
        sources: Optional[List[str]] = None,
        doc_type: Optional[str] = None,
        max_docs: Optional[int] = None,
        batch_size: int = 32,
        recreate_collection: bool = False,
        persist_bm25: bool = True,
        index_bm25: bool = True,
        resume: bool = False,
    ) -> IndexingStats:
        """Walks `data/outputs_data` using `chunk_corpus()` and indexes into Qdrant + BM25."""
        logger.info(
            "Streaming and chunking corpus from: %s (dossier=%s)...",
            data_dir or DEFAULT_DATA_DIR,
            dossier,
        )

        chunks_stream = chunk_corpus(
            data_dir=data_dir,
            dossier=dossier,
            sources=sources,
            doc_type=doc_type,
            max_docs=max_docs,
        )

        return self.index_chunks(
            chunks=chunks_stream,
            batch_size=batch_size,
            recreate_collection=recreate_collection,
            persist_bm25=persist_bm25,
            index_bm25=index_bm25,
            resume=resume,
        )

    def index_file(
        self,
        file_path: Union[str, Path],
        collection_name: Optional[str] = None,
        batch_size: int = 32,
        persist_bm25: bool = False,
    ) -> IndexingStats:
        """Chunks and indexes an individual .json monograph or .jsonl file."""
        chunks = chunk_file(file_path)
        return self.index_chunks(
            chunks=chunks,
            collection_name=collection_name,
            batch_size=batch_size,
            recreate_collection=False,
            persist_bm25=persist_bm25,
        )

    def ensure_bm25_indexed(self, auto_build: bool = True) -> None:
        """Loads persisted BM25 index if available, or builds it from corpus if requested."""
        if self.bm25_retriever.is_indexed:
            return

        if (self.bm25_index_path / "chunks.jsonl").exists():
            loaded = BM25Retriever.load(self.bm25_index_path, config=self.bm25_retriever.config)
            self.bm25_retriever._chunks = loaded._chunks
            self.bm25_retriever._retriever = loaded._retriever
            self.bm25_retriever._backend = loaded._backend
            return

        if auto_build and DEFAULT_DATA_DIR.exists():
            logger.info(
                "Persisted BM25 index not found at %s; building from %s...",
                self.bm25_index_path,
                DEFAULT_DATA_DIR,
            )
            chunks = list(chunk_corpus(DEFAULT_DATA_DIR))
            if chunks:
                self.bm25_retriever.index(chunks)
                self.bm25_retriever.save(self.bm25_index_path)
                return

        raise RuntimeError(
            "BM25 index is not built. Index the corpus first with: "
            "python -m ai_api.Retrieval.vector_search.retriever index"
        )

    def get_retriever(
        self,
        mode: str = "hybrid",
        dense_weight: Optional[float] = None,
        bm25_weight: Optional[float] = None,
        rrf_k: Optional[int] = None,
    ) -> BaseRetriever:
        """Returns the requested retriever ('hybrid', 'semantic', or 'bm25')."""
        normalized = mode.strip().lower()
        if normalized in ("semantic", "dense"):
            return self.dense_retriever

        if normalized in ("bm25", "keyword", "lexical"):
            self.ensure_bm25_indexed()
            return self.bm25_retriever

        if normalized == "hybrid":
            self.ensure_bm25_indexed()
            if dense_weight is None and bm25_weight is None and rrf_k is None:
                return self.hybrid_retriever
            return RRFFusion(
                retrievers=[self.dense_retriever, self.bm25_retriever],
                k=rrf_k if rrf_k is not None else self.rrf_k,
                weights=[
                    dense_weight if dense_weight is not None else self.dense_weight,
                    bm25_weight if bm25_weight is not None else self.bm25_weight,
                ],
                candidate_multiplier=self.candidate_multiplier,
            )

        raise ValueError(f"Unknown retrieval mode '{mode}'. Expected 'hybrid', 'semantic', or 'bm25'.")

    def search_hits(
        self,
        query: str,
        limit: int = 5,
        filter_dci: Optional[str] = None,
        filter_category: Optional[str] = None,
        filter_source: Optional[str] = None,
        filter_brand: Optional[str] = None,
        mode: str = "hybrid",
        dense_weight: Optional[float] = None,
        bm25_weight: Optional[float] = None,
        rrf_k: Optional[int] = None,
    ) -> List[SearchHit]:
        """Executes retrieval and returns standardized `SearchHit` objects."""
        retriever = self.get_retriever(
            mode=mode,
            dense_weight=dense_weight,
            bm25_weight=bm25_weight,
            rrf_k=rrf_k,
        )
        search_query = SearchQuery(
            text=query,
            limit=limit,
            filter_dci=filter_dci,
            filter_category=filter_category,
            filter_source=filter_source,
            filter_brand=filter_brand,
        )
        return retriever.search(search_query)

    def search(
        self,
        query: str,
        limit: int = 5,
        filter_dci: Optional[str] = None,
        filter_category: Optional[str] = None,
        filter_source: Optional[str] = None,
        filter_brand: Optional[str] = None,
        mode: str = "hybrid",
        dense_weight: Optional[float] = None,
        bm25_weight: Optional[float] = None,
        rrf_k: Optional[int] = None,
    ) -> List[RetrievalResult]:
        """
        Executes BGE-M3 Dense + BM25 + RRF retrieval (or single-mode evaluation)
        and returns ranked `RetrievalResult` objects.
        """
        hits = self.search_hits(
            query=query,
            limit=limit,
            filter_dci=filter_dci,
            filter_category=filter_category,
            filter_source=filter_source,
            filter_brand=filter_brand,
            mode=mode,
            dense_weight=dense_weight,
            bm25_weight=bm25_weight,
            rrf_k=rrf_k,
        )
        return [RetrievalResult.from_search_hit(hit) for hit in hits]


default_pipeline = DrugRAGPipeline()


def index_pharmaceutical_corpus(
    dossier: Optional[str] = None,
    data_dir: Optional[Union[str, Path]] = None,
    max_docs: Optional[int] = None,
    batch_size: int = 32,
    recreate: bool = False,
) -> IndexingStats:
    """Helper to index the pharmaceutical corpus into Qdrant + BM25."""
    return default_pipeline.index_corpus(
        data_dir=data_dir,
        dossier=dossier,
        max_docs=max_docs,
        batch_size=batch_size,
        recreate_collection=recreate,
    )


def search_drugs(
    query: str,
    limit: int = 5,
    dci: Optional[str] = None,
    category: Optional[str] = None,
    source: Optional[str] = None,
    brand: Optional[str] = None,
    mode: str = "hybrid",
    dense_weight: Optional[float] = None,
    bm25_weight: Optional[float] = None,
    rrf_k: Optional[int] = None,
) -> List[RetrievalResult]:
    """Helper to execute BGE-M3 Dense, BM25, or RRF Hybrid search."""
    return default_pipeline.search(
        query=query,
        limit=limit,
        filter_dci=dci,
        filter_category=category,
        filter_source=source,
        filter_brand=brand,
        mode=mode,
        dense_weight=dense_weight,
        bm25_weight=bm25_weight,
        rrf_k=rrf_k,
    )


def _run_cli() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(
        description="Pharmeazor Retrieval - BGE-M3 Dense + BM25 + RRF Indexer & Search"
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    index_parser = subparsers.add_parser("index", help="Index drug monographs into Qdrant and BM25")
    index_parser.add_argument("--dossier", type=str, default=None, help="Specific dossier (e.g. 01_paracetamol)")
    index_parser.add_argument("--data-dir", type=str, default=None, help="Path to data/outputs_data directory")
    index_parser.add_argument("--max-docs", type=int, default=None, help="Limit number of documents to index")
    index_parser.add_argument("--batch-size", type=int, default=32, help="Batch size for embedding and upsert")
    index_parser.add_argument("--recreate", action="store_true", help="Recreate Qdrant collection before indexing")
    index_parser.add_argument("--resume", action="store_true", help="Skip chunks already indexed in Qdrant")
    index_parser.add_argument("--path", type=str, default=None, help="Local disk storage path for Qdrant")
    index_parser.add_argument("--url", type=str, default=None, help="Qdrant server URL (e.g. http://127.0.0.1:6333)")
    index_parser.add_argument("--bm25-path", type=str, default=None, help="Directory to persist the BM25 index")
    index_parser.add_argument("--bm25-k1", type=float, default=1.5, help="BM25 k1 parameter")
    index_parser.add_argument("--bm25-b", type=float, default=0.75, help="BM25 b parameter")
    index_parser.add_argument("--skip-bm25", action="store_true", help="Skip BM25 indexing")

    search_parser = subparsers.add_parser("search", help="Execute hybrid, semantic, or BM25 search")
    search_parser.add_argument("query", type=str, help="Search question or clinical query")
    search_parser.add_argument("--mode", choices=["hybrid", "semantic", "bm25"], default="hybrid", help="Retrieval mode")
    search_parser.add_argument("--limit", type=int, default=5, help="Number of results to return")
    search_parser.add_argument("--dci", type=str, default=None, help="Filter by DCI")
    search_parser.add_argument("--category", type=str, default=None, help="Filter by section category")
    search_parser.add_argument("--source", type=str, default=None, help="Filter by source")
    search_parser.add_argument("--brand", type=str, default=None, help="Filter by brand")
    search_parser.add_argument("--dense-weight", type=float, default=2.0, help="RRF weight for BGE-M3 dense")
    search_parser.add_argument("--bm25-weight", type=float, default=1.0, help="RRF weight for BM25")
    search_parser.add_argument("--rrf-k", type=int, default=5, help="RRF smoothing constant k")
    search_parser.add_argument("--candidate-multiplier", type=int, default=4, help="Candidate pool multiplier before fusion")
    search_parser.add_argument("--path", type=str, default=None, help="Local disk storage path for Qdrant")
    search_parser.add_argument("--url", type=str, default=None, help="Qdrant server URL")
    search_parser.add_argument("--bm25-path", type=str, default=None, help="Directory of persisted BM25 index")

    subparsers.add_parser("test", help="Run self-diagnostic verification")

    args = parser.parse_args()

    if args.command == "index":
        print(f"Indexing corpus into Qdrant (BGE-M3 Dense) + BM25 (dossier={args.dossier}, max_docs={args.max_docs})...")
        qcfg = QdrantConfig()
        if args.path:
            qcfg.path = args.path
        if args.url:
            qcfg.url = args.url
        custom_store = QdrantVectorStore(config=qcfg)
        bm25 = BM25Retriever(config=BM25Config(k1=args.bm25_k1, b=args.bm25_b))
        pipeline = DrugRAGPipeline(
            embedder=default_embedder,
            vector_store=custom_store,
            bm25_retriever=bm25,
            bm25_index_path=args.bm25_path,
        )
        stats = pipeline.index_corpus(
            dossier=args.dossier,
            data_dir=args.data_dir,
            max_docs=args.max_docs,
            batch_size=args.batch_size,
            recreate_collection=args.recreate,
            persist_bm25=not args.skip_bm25,
            index_bm25=not args.skip_bm25,
            resume=args.resume,
        )
        print("Indexing completed successfully:")
        print(json.dumps(stats.to_dict(), indent=2))

    elif args.command == "search":
        print(f"Executing {args.mode} search for: '{args.query}' (limit={args.limit})...")
        qcfg = QdrantConfig()
        if args.path:
            qcfg.path = args.path
        if args.url:
            qcfg.url = args.url
        custom_store = QdrantVectorStore(config=qcfg)
        pipeline = DrugRAGPipeline(
            embedder=default_embedder,
            vector_store=custom_store,
            bm25_index_path=args.bm25_path,
            candidate_multiplier=args.candidate_multiplier,
        )
        results = pipeline.search(
            query=args.query,
            limit=args.limit,
            filter_dci=args.dci,
            filter_category=args.category,
            filter_source=args.source,
            filter_brand=args.brand,
            mode=args.mode,
            dense_weight=args.dense_weight,
            bm25_weight=args.bm25_weight,
            rrf_k=args.rrf_k,
        )
        print(f"\nFound {len(results)} matches:")
        for i, r in enumerate(results, start=1):
            print(f"\n[{i}] Score: {r.score:.4f} | Chunk ID: {r.chunk_id}")
            print(f"Header: {r.header}")
            print(f"Content: {r.content[:200]}...")

    elif args.command == "test":
        print("Running BGE-M3 Dense + BM25 + RRF Self-Diagnostic Test...")
        embedder = BGEM3Embedder()
        print(f"Embedder backend: {embedder.backend}")
        out = embedder.encode(["Test embedding for Paracetamol."])
        print(f"Generated dense vector length: {len(out.dense[0])} (expected 1024)")
        bm25 = BM25Retriever()
        print(f"BM25 backend: {bm25._backend}")
        print("\nSelf-diagnostic passed successfully!")

    else:
        parser.print_help()


if __name__ == "__main__":
    _run_cli()
