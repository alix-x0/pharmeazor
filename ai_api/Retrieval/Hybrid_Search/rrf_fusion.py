import logging
from dataclasses import replace
from typing import Dict, List, Optional, Sequence

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery

logger = logging.getLogger(__name__)


def document_key(hit: SearchHit) -> str:
    """Return a stable document identifier for a hit.

    Chunks belonging to the same source file share the same key. When the
    retriever does not expose file metadata, fall back to the chunk id so the
    behaviour remains identical to chunk-level fusion.
    """
    metadata = hit.metadata or {}
    dossier = str(metadata.get("dossier") or "").strip()
    file_name = str(metadata.get("file_name") or "").strip()
    if file_name:
        return f"{dossier}/{file_name}".strip("/")
    return hit.chunk_id


class RRFFusion(BaseRetriever):
    """Reciprocal Rank Fusion (RRF) combining two or more `BaseRetriever`s.

    Parameters
    ----------
    k:
        RRF smoothing constant. Smaller values make the fusion more sensitive
        to rank position; large values (e.g. 60) make presence in both lists
        dominate the final ordering.
    weights:
        Per-retriever weights. They must match the order of ``retrievers``.
    candidate_multiplier:
        Each retriever is queried with ``limit * candidate_multiplier`` hits
        before fusion. A larger pool prevents relevant candidates that only one
        retriever found from being discarded.
    candidate_limit:
        Optional absolute candidate pool size. Overrides
        ``limit * candidate_multiplier`` when provided.
    aggregate_by:
        ``"document"`` (default) deduplicates by ``(dossier, file_name)`` and
        returns the best chunk per document. ``"chunk"`` preserves the legacy
        chunk-level behaviour.
    """

    def __init__(
        self,
        retrievers: Sequence[BaseRetriever],
        k: int = 60,
        weights: Optional[Sequence[float]] = None,
        candidate_multiplier: int = 3,
        candidate_limit: Optional[int] = None,
        aggregate_by: str = "document",
    ):
        if len(retrievers) < 2:
            raise ValueError("Need at least 2 retrievers for RRF fusion")
        if k < 1:
            raise ValueError("RRF constant k must be >= 1")
        if candidate_multiplier < 1:
            raise ValueError("candidate_multiplier must be >= 1")
        if candidate_limit is not None and candidate_limit < 1:
            raise ValueError("candidate_limit must be >= 1")
        if aggregate_by not in {"document", "chunk"}:
            raise ValueError("aggregate_by must be 'document' or 'chunk'")

        if weights is None:
            resolved_weights = [1.0] * len(retrievers)
        else:
            resolved_weights = [float(w) for w in weights]
            if len(resolved_weights) != len(retrievers):
                raise ValueError("weights length must match retrievers length")
            if any(w < 0.0 for w in resolved_weights):
                raise ValueError("RRF weights must be non-negative")

        self.retrievers = list(retrievers)
        self.k = k
        self.weights = resolved_weights
        self.candidate_multiplier = candidate_multiplier
        self.candidate_limit = candidate_limit
        self.aggregate_by = aggregate_by

    @property
    def name(self) -> str:
        return "hybrid_rrf"

    def _key(self, hit: SearchHit) -> str:
        return document_key(hit) if self.aggregate_by == "document" else hit.chunk_id

    def search(self, query: SearchQuery) -> List[SearchHit]:
        pool_size = self.candidate_limit or query.limit * self.candidate_multiplier
        candidate_query = replace(query, limit=pool_size)

        fused: Dict[str, float] = {}
        best_hit: Dict[str, SearchHit] = {}
        best_rank: Dict[str, int] = {}
        successful_retrievers = 0
        last_error: Optional[Exception] = None

        for retriever, weight in zip(self.retrievers, self.weights):
            if weight == 0.0:
                continue

            try:
                hits = retriever.search(candidate_query)
            except Exception as exc:
                logger.warning(
                    "RRF sub-retriever '%s' failed (%s: %s); skipping it.",
                    getattr(retriever, "name", type(retriever).__name__),
                    type(exc).__name__,
                    exc,
                )
                last_error = exc
                continue

            successful_retrievers += 1

            # Deduplicate within a single ranked list: a document contributes
            # only its best-ranked chunk to that list's RRF score. This avoids
            # one document flooding the pool with several chunks.
            seen_in_list: set[str] = set()
            for hit in hits:
                key = self._key(hit)
                if key in seen_in_list:
                    continue
                seen_in_list.add(key)

                fused[key] = fused.get(key, 0.0) + weight * (
                    1.0 / (self.k + hit.rank)
                )
                if key not in best_hit or hit.rank < best_hit[key].rank:
                    best_hit[key] = hit
                if key not in best_rank or hit.rank < best_rank[key]:
                    best_rank[key] = hit.rank

        if successful_retrievers == 0 and last_error is not None:
            raise last_error

        ordered = sorted(
            fused,
            key=lambda key: (-fused[key], best_rank.get(key, 0), key),
        )

        hits: List[SearchHit] = []
        for rank, key in enumerate(ordered[: query.limit], start=1):
            original = best_hit[key]
            metadata = dict(original.metadata)
            if self.aggregate_by == "document":
                metadata["fusion_document_key"] = key
            hits.append(
                SearchHit(
                    chunk_id=original.chunk_id,
                    score=fused[key],
                    rank=rank,
                    content=original.content,
                    header=original.header,
                    section_category=original.section_category,
                    metadata=metadata,
                )
            )

        return hits
