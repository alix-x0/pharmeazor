"""
Augmentation RAG pipeline connecting Keyword (BM25), Semantic (Dense BGE-M3/Qdrant),
and Hybrid (RRF Fusion) retrieval to Groq's openai/gpt-oss-120b model under strict
clinical grounding and abstention rules.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from ai_api.Augmentation.inference_rules import format_conflict_notice
from ai_api.Augmentation.rules import (
    apply_rag_hit_rules,
    build_rag_messages,
    detect_language,
    get_abstention_message,
    get_greeting_response,
    is_abstention_response,
    is_conversational_greeting,
)
from ai_api.Generation.llm_client import GroqOSSClient, LLMConfig
from ai_api.Retrieval.Hybrid_Search.rrf_fusion import RRFFusion
from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery

logger = logging.getLogger(__name__)

MODE_ALIASES: Dict[str, str] = {
    "hybrid": "hybrid",
    "hybrid_rrf": "hybrid",
    "rrf": "hybrid",
    "keyword": "keyword",
    "bm25": "keyword",
    "semantic": "semantic",
    "dense": "semantic",
}

CANONICAL_MODES: tuple[str, ...] = ("keyword", "semantic", "hybrid")


def normalize_mode(mode: Optional[str], default: str = "hybrid") -> str:
    """Normalize search mode names and aliases to 'keyword', 'semantic', or 'hybrid'."""
    raw = (mode or default).strip().lower()
    canonical = MODE_ALIASES.get(raw)
    if canonical is None:
        valid = ", ".join(sorted(MODE_ALIASES))
        raise ValueError(f"Unsupported search mode '{mode}'. Expected one of: {valid}.")
    return canonical


def _hit_to_source(hit: SearchHit) -> Dict[str, Any]:
    """Extract a clean citation summary from a SearchHit."""
    md = hit.metadata or {}
    return {
        "rank": hit.rank,
        "chunk_id": hit.chunk_id,
        "score": round(float(hit.score), 6),
        "section_category": hit.section_category,
        "header": hit.header,
        "brand": md.get("brand"),
        "dci": md.get("dci"),
        "source": md.get("source"),
    }


@dataclass
class RAGAnswer:
    """Structured response produced by AugmentedRAG."""

    question: str
    answer: str
    mode: str
    retriever_name: str
    model: str
    abstained: bool
    hits: List[SearchHit] = field(default_factory=list)
    sources: List[Dict[str, Any]] = field(default_factory=list)
    versions: List[Dict[str, Any]] = field(default_factory=list)
    conflicts: List[Dict[str, Any]] = field(default_factory=list)
    latency_seconds: float = 0.0
    usage: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.answer,
            "mode": self.mode,
            "retriever_name": self.retriever_name,
            "model": self.model,
            "abstained": self.abstained,
            "total_retrieved": len(self.hits),
            "sources": list(self.sources),
            "versions": list(self.versions),
            "conflicts": list(self.conflicts),
            "hits": [hit.to_dict() for hit in self.hits],
            "latency_seconds": round(self.latency_seconds, 4),
            "usage": dict(self.usage),
        }


class AugmentedRAG:
    """
    Connects Pharmeazor's Retrieval engines (keyword BM25, semantic Dense, hybrid RRF)
    to Groq's openai/gpt-oss-120b model under strict clinical AI rules.
    """

    def __init__(
        self,
        *,
        keyword_retriever: Optional[BaseRetriever] = None,
        semantic_retriever: Optional[BaseRetriever] = None,
        hybrid_retriever: Optional[BaseRetriever] = None,
        llm_client: Optional[GroqOSSClient] = None,
        default_mode: str = "hybrid",
        min_score: Optional[float] = None,
        abstain_on_empty: bool = True,
        extra_rules: Optional[Sequence[str]] = None,
        max_chars_per_hit: Optional[int] = None,
        rrf_k: int = 5,
        rrf_weights: Optional[Sequence[float]] = None,
        candidate_multiplier: int = 4,
    ):
        self.keyword_retriever = keyword_retriever
        self.semantic_retriever = semantic_retriever

        if hybrid_retriever is not None:
            self.hybrid_retriever: Optional[BaseRetriever] = hybrid_retriever
        elif keyword_retriever is not None and semantic_retriever is not None:
            self.hybrid_retriever = RRFFusion(
                [keyword_retriever, semantic_retriever],
                k=rrf_k,
                weights=list(rrf_weights) if rrf_weights is not None else [1.0, 2.0],
                candidate_multiplier=candidate_multiplier,
            )
        else:
            self.hybrid_retriever = None

        self.llm_client = llm_client or GroqOSSClient(LLMConfig.from_env())
        self.default_mode = normalize_mode(default_mode)
        self.min_score = min_score
        self.abstain_on_empty = abstain_on_empty
        self.extra_rules = tuple(extra_rules) if extra_rules else None
        self.max_chars_per_hit = max_chars_per_hit

        self._retrievers: Dict[str, Optional[BaseRetriever]] = {
            "keyword": self.keyword_retriever,
            "semantic": self.semantic_retriever,
            "hybrid": self.hybrid_retriever,
        }

    @classmethod
    def from_corpus(
        cls,
        *,
        chunks: Optional[Sequence[Any]] = None,
        data_dir: Optional[Union[str, Path]] = None,
        dossier: Optional[str] = None,
        max_docs: Optional[int] = None,
        bm25_index_dir: Optional[Union[str, Path]] = None,
        embedder: Optional[Any] = None,
        vector_store: Optional[Any] = None,
        qdrant_url: Optional[str] = None,
        qdrant_path: Optional[str] = None,
        collection_name: Optional[str] = None,
        llm_config: Optional[LLMConfig] = None,
        enable_keyword: bool = True,
        enable_semantic: bool = True,
        default_mode: Optional[str] = None,
        **kwargs: Any,
    ) -> "AugmentedRAG":
        """
        Build an AugmentedRAG instance wired to BM25Retriever, DenseRetriever,
        RRFFusion, and GroqOSSClient.
        """
        keyword_retriever: Optional[BaseRetriever] = None
        semantic_retriever: Optional[BaseRetriever] = None

        if enable_keyword:
            from ai_api.Retrieval.Keyword_Search.bm25_retrieval import BM25Retriever
            from ai_api.Retrieval.vector_search.chunking import chunk_corpus

            if bm25_index_dir is not None and chunks is None:
                keyword_retriever = BM25Retriever.load(bm25_index_dir)
            else:
                corpus_chunks = (
                    list(chunks)
                    if chunks is not None
                    else list(chunk_corpus(data_dir=data_dir, dossier=dossier, max_docs=max_docs))
                )
                bm25 = BM25Retriever()
                bm25.index(corpus_chunks)
                keyword_retriever = bm25

        if enable_semantic:
            from ai_api.Retrieval.Semantic_Search.dense_retrieval import DenseRetriever
            from ai_api.Retrieval.vector_search.embedding import BGEM3Embedder
            from ai_api.Retrieval.vector_search.vector_store import (
                QdrantConfig,
                QdrantVectorStore,
                default_store,
            )

            resolved_embedder = embedder or BGEM3Embedder()
            if vector_store is not None:
                resolved_store = vector_store
            elif qdrant_url is None and qdrant_path is None and collection_name is None:
                resolved_store = default_store
            else:
                q_cfg = QdrantConfig.from_env()
                if qdrant_url:
                    q_cfg.mode = "server"
                    q_cfg.url = qdrant_url
                if qdrant_path:
                    q_cfg.mode = "local"
                    q_cfg.path = qdrant_path
                if collection_name:
                    q_cfg.collection_name = collection_name
                resolved_store = QdrantVectorStore(config=q_cfg)

            semantic_retriever = DenseRetriever(resolved_embedder, resolved_store)

        if default_mode is None:
            if keyword_retriever and semantic_retriever:
                resolved_mode = "hybrid"
            elif keyword_retriever:
                resolved_mode = "keyword"
            elif semantic_retriever:
                resolved_mode = "semantic"
            else:
                resolved_mode = "hybrid"
        else:
            resolved_mode = default_mode

        llm_client = GroqOSSClient(llm_config or LLMConfig.from_env())
        return cls(
            keyword_retriever=keyword_retriever,
            semantic_retriever=semantic_retriever,
            llm_client=llm_client,
            default_mode=resolved_mode,
            **kwargs,
        )

    def available_modes(self) -> List[str]:
        """Return retrieval modes currently configured on this instance."""
        return [mode for mode in CANONICAL_MODES if self._retrievers.get(mode) is not None]

    def get_retriever(self, mode: Optional[str] = None) -> Tuple[str, BaseRetriever]:
        """Resolve a retrieval mode ('keyword', 'semantic', 'hybrid') to its BaseRetriever."""
        canonical = normalize_mode(mode, default=self.default_mode)
        retriever = self._retrievers.get(canonical)
        if retriever is None:
            configured = ", ".join(self.available_modes()) or "none"
            raise ValueError(
                f"Retriever for mode '{canonical}' is not configured. "
                f"Available modes: {configured}."
            )
        return canonical, retriever

    def _build_query(
        self,
        query: Union[str, SearchQuery],
        *,
        limit: int,
        filter_dci: Optional[str],
        filter_category: Optional[str],
        filter_source: Optional[str],
        filter_brand: Optional[str],
    ) -> SearchQuery:
        if isinstance(query, SearchQuery):
            clean_text = query.text.strip()
            if not clean_text:
                raise ValueError("Search query text cannot be empty.")
            return SearchQuery(
                text=clean_text,
                limit=query.limit,
                filter_dci=query.filter_dci if query.filter_dci is not None else filter_dci,
                filter_category=(
                    query.filter_category
                    if query.filter_category is not None
                    else filter_category
                ),
                filter_source=(
                    query.filter_source if query.filter_source is not None else filter_source
                ),
                filter_brand=query.filter_brand if query.filter_brand is not None else filter_brand,
            )

        clean_text = str(query).strip()
        if not clean_text:
            raise ValueError("Question cannot be empty.")
        return SearchQuery(
            text=clean_text,
            limit=limit,
            filter_dci=filter_dci,
            filter_category=filter_category,
            filter_source=filter_source,
            filter_brand=filter_brand,
        )

    def _filter_hits(self, hits: Sequence[SearchHit]) -> List[SearchHit]:
        filtered: List[SearchHit] = []
        for hit in hits:
            if not (hit.content or "").strip():
                continue
            if self.min_score is not None and hit.score < self.min_score:
                continue
            filtered.append(hit)

        if len(filtered) == len(hits):
            return list(filtered)

        return [
            SearchHit(
                chunk_id=hit.chunk_id,
                score=hit.score,
                rank=idx,
                content=hit.content,
                header=hit.header,
                section_category=hit.section_category,
                metadata=dict(hit.metadata),
            )
            for idx, hit in enumerate(filtered, start=1)
        ]

    def retrieve(
        self,
        query: Union[str, SearchQuery],
        *,
        mode: Optional[str] = None,
        limit: int = 5,
        filter_dci: Optional[str] = None,
        filter_category: Optional[str] = None,
        filter_source: Optional[str] = None,
        filter_brand: Optional[str] = None,
    ) -> Tuple[str, str, List[SearchHit]]:
        """Execute retrieval in the requested mode and return (mode, retriever_name, hits)."""
        canonical_mode, retriever = self.get_retriever(mode)
        search_query = self._build_query(
            query,
            limit=limit,
            filter_dci=filter_dci,
            filter_category=filter_category,
            filter_source=filter_source,
            filter_brand=filter_brand,
        )
        raw_hits = retriever.search(search_query)
        hits = self._filter_hits(raw_hits)
        return canonical_mode, retriever.name, hits

    def answer(
        self,
        query: Union[str, SearchQuery],
        *,
        mode: Optional[str] = None,
        limit: int = 5,
        filter_dci: Optional[str] = None,
        filter_category: Optional[str] = None,
        filter_source: Optional[str] = None,
        filter_brand: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> RAGAnswer:
        """
        Retrieve relevant passages via keyword, semantic, or hybrid search and generate
        a rule-compliant answer using openai/gpt-oss-120b.
        """
        started = time.perf_counter()
        question_text = query.text.strip() if isinstance(query, SearchQuery) else str(query).strip()
        if not question_text:
            raise ValueError("Question cannot be empty.")

        canonical_mode, retriever = self.get_retriever(mode)
        retriever_name = retriever.name

        if is_conversational_greeting(question_text):
            elapsed = time.perf_counter() - started
            return RAGAnswer(
                question=question_text,
                answer=get_greeting_response(question_text),
                mode=canonical_mode,
                retriever_name=retriever_name,
                model=self.llm_client.config.model,
                abstained=False,
                hits=[],
                sources=[],
                versions=[],
                conflicts=[],
                latency_seconds=elapsed,
            )

        canonical_mode, retriever_name, hits = self.retrieve(
            query,
            mode=mode,
            limit=limit,
            filter_dci=filter_dci,
            filter_category=filter_category,
            filter_source=filter_source,
            filter_brand=filter_brand,
        )

        if not hits and self.abstain_on_empty:
            elapsed = time.perf_counter() - started
            return RAGAnswer(
                question=question_text,
                answer=get_abstention_message(question_text),
                mode=canonical_mode,
                retriever_name=retriever_name,
                model=self.llm_client.config.model,
                abstained=True,
                hits=[],
                sources=[],
                versions=[],
                conflicts=[],
                latency_seconds=elapsed,
            )

        hit_decision = apply_rag_hit_rules(hits) if hits else {
            "ranked_hits": [],
            "versions": [],
            "conflicts": [],
        }
        messages = build_rag_messages(
            question_text,
            hits,
            extra_rules=self.extra_rules,
            max_chars_per_hit=self.max_chars_per_hit,
            hit_decision=hit_decision,
        )
        llm_response = self.llm_client.generate(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        elapsed = time.perf_counter() - started

        conflicts = hit_decision.get("conflicts", [])
        answer_text = llm_response.content
        abstained = is_abstention_response(answer_text)
        if conflicts and not abstained:
            notice = format_conflict_notice(
                conflicts,
                detect_language(question_text),
            )
            if notice:
                answer_text = f"{answer_text.rstrip()}\n\n{notice}".strip()

        return RAGAnswer(
            question=question_text,
            answer=answer_text,
            mode=canonical_mode,
            retriever_name=retriever_name,
            model=llm_response.model,
            abstained=abstained,
            hits=hits,
            sources=[] if abstained else [_hit_to_source(hit) for hit in hits],
            versions=hit_decision.get("versions", []),
            conflicts=conflicts,
            latency_seconds=elapsed,
            usage=llm_response.usage,
        )

    def compare_modes(
        self,
        query: Union[str, SearchQuery],
        *,
        modes: Optional[Sequence[str]] = None,
        limit: int = 5,
        filter_dci: Optional[str] = None,
        filter_category: Optional[str] = None,
        filter_source: Optional[str] = None,
        filter_brand: Optional[str] = None,
    ) -> Dict[str, RAGAnswer]:
        """Run the same question across keyword, semantic, and/or hybrid modes."""
        selected = [normalize_mode(m) for m in modes] if modes else self.available_modes()
        return {
            mode_name: self.answer(
                query,
                mode=mode_name,
                limit=limit,
                filter_dci=filter_dci,
                filter_category=filter_category,
                filter_source=filter_source,
                filter_brand=filter_brand,
            )
            for mode_name in selected
        }


SearchEngineRAG = AugmentedRAG


def _run_cli() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(
        description="Run Pharmeazor Augmentation RAG (Keyword / Semantic / Hybrid) with openai/gpt-oss-120b"
    )
    parser.add_argument("question", type=str, help="Clinical or medication question")
    parser.add_argument(
        "--mode",
        type=str,
        default="hybrid",
        choices=["keyword", "semantic", "hybrid", "all"],
        help="Search mode to run (default: hybrid)",
    )
    parser.add_argument("--limit", type=int, default=5, help="Number of chunks to retrieve")
    parser.add_argument("--dci", type=str, default=None, help="Filter by DCI")
    parser.add_argument("--category", type=str, default=None, help="Filter by section category")
    parser.add_argument("--source", type=str, default=None, help="Filter by source (anpp, bdpm...)")
    parser.add_argument("--brand", type=str, default=None, help="Filter by brand name")
    parser.add_argument("--dossier", type=str, default=None, help="Corpus dossier for BM25 indexing")
    parser.add_argument("--max-docs", type=int, default=None, help="Max docs for BM25 indexing")
    parser.add_argument("--bm25-dir", type=str, default=None, help="Persisted BM25 index directory")
    parser.add_argument("--qdrant-url", type=str, default=None, help="Qdrant server URL")
    parser.add_argument("--qdrant-path", type=str, default=None, help="Qdrant local storage path")
    parser.add_argument("--collection", type=str, default=None, help="Qdrant collection name")
    parser.add_argument("--json", action="store_true", help="Print full JSON payload")

    args = parser.parse_args()

    enable_keyword = args.mode in ("keyword", "hybrid", "all")
    enable_semantic = args.mode in ("semantic", "hybrid", "all")

    rag = AugmentedRAG.from_corpus(
        dossier=args.dossier,
        max_docs=args.max_docs,
        bm25_index_dir=args.bm25_dir,
        qdrant_url=args.qdrant_url,
        qdrant_path=args.qdrant_path,
        collection_name=args.collection,
        enable_keyword=enable_keyword,
        enable_semantic=enable_semantic,
    )

    if args.mode == "all":
        results = rag.compare_modes(
            args.question,
            limit=args.limit,
            filter_dci=args.dci,
            filter_category=args.category,
            filter_source=args.source,
            filter_brand=args.brand,
        )
        if args.json:
            print(json.dumps({k: v.to_dict() for k, v in results.items()}, indent=2, ensure_ascii=False))
            return
        for mode_name, res in results.items():
            print(f"\n=== MODE: {mode_name} ({res.retriever_name}) | model={res.model} | abstained={res.abstained} ===")
            print(res.answer)
            print(f"Sources ({len(res.sources)}):", [s["chunk_id"] for s in res.sources])
    else:
        res = rag.answer(
            args.question,
            mode=args.mode,
            limit=args.limit,
            filter_dci=args.dci,
            filter_category=args.category,
            filter_source=args.source,
            filter_brand=args.brand,
        )
        if args.json:
            print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
            return
        print(f"Mode: {res.mode} ({res.retriever_name}) | Model: {res.model} | Abstained: {res.abstained}")
        print(f"Latency: {res.latency_seconds:.2f}s | Sources: {len(res.sources)}\n")
        print(res.answer)


if __name__ == "__main__":
    _run_cli()
