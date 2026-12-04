"""
Pharmeazor Retrieval Package
============================
Unified BGE-M3 Dense + BM25 + RRF Hybrid Retrieval Architecture:
- base.py: Shared SearchQuery, SearchHit, BaseRetriever contract
- Keyword_Search/: BM25 lexical retrieval (`BM25Retriever`, `BM25Config`)
- Semantic_Search/: BGE-M3 dense retrieval (`DenseRetriever`)
- Hybrid_Search/: Reciprocal Rank Fusion (`RRFFusion`)
- vector_search/: Chunking, BGE-M3 embedding, Qdrant store, and pipeline orchestration
- knowledge_graph/: Clinical Knowledge Graph & ontology
"""

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.Hybrid_Search.rrf_fusion import RRFFusion
from ai_api.Retrieval.vector_search import (
    BGEM3Embedder,
    ChunkingConfig,
    DrugChunk,
    DrugChunker,
    DrugRAGPipeline,
    EmbeddingConfig,
    EmbeddingOutput,
    IndexingStats,
    QdrantConfig,
    QdrantVectorStore,
    RetrievalResult,
    default_chunker,
    default_embedder,
    default_pipeline,
    default_store,
    index_pharmaceutical_corpus,
    search_drugs,
)
from ai_api.Retrieval.Keyword_Search.bm25_retrieval import BM25Config, BM25Retriever
from ai_api.Retrieval.Semantic_Search.dense_retrieval import DenseRetriever

__all__ = [
    "BaseRetriever",
    "SearchQuery",
    "SearchHit",
    "BM25Config",
    "BM25Retriever",
    "DenseRetriever",
    "RRFFusion",
    "BGEM3Embedder",
    "EmbeddingConfig",
    "EmbeddingOutput",
    "ChunkingConfig",
    "DrugChunk",
    "DrugChunker",
    "QdrantConfig",
    "QdrantVectorStore",
    "DrugRAGPipeline",
    "IndexingStats",
    "RetrievalResult",
    "default_chunker",
    "default_embedder",
    "default_store",
    "default_pipeline",
    "index_pharmaceutical_corpus",
    "search_drugs",
]
