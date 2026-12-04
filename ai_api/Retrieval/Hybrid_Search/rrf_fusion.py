from dataclasses import replace
from typing import Dict, List, Optional, Sequence

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery


class RRFFusion(BaseRetriever):
    """Reciprocal Rank Fusion (RRF) combining two or more `BaseRetriever`s."""

    def __init__(
        self,
        retrievers: Sequence[BaseRetriever],
        k: int = 60,
        weights: Optional[Sequence[float]] = None,
        candidate_multiplier: int = 3,
    ):
        if len(retrievers) < 2:
            raise ValueError("Need at least 2 retrievers for RRF fusion")
        if k < 1:
            raise ValueError("RRF constant k must be >= 1")
        if candidate_multiplier < 1:
            raise ValueError("candidate_multiplier must be >= 1")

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

    @property
    def name(self) -> str:
        return "hybrid_rrf"

    def search(self, query: SearchQuery) -> List[SearchHit]:
        candidate_query = replace(query, limit=query.limit * self.candidate_multiplier)

        fused: Dict[str, float] = {}
        data: Dict[str, SearchHit] = {}

        for retriever, weight in zip(self.retrievers, self.weights):
            if weight == 0.0:
                continue
            for hit in retriever.search(candidate_query):
                fused[hit.chunk_id] = fused.get(hit.chunk_id, 0.0) + weight * (
                    1.0 / (self.k + hit.rank)
                )
                if hit.chunk_id not in data:
                    data[hit.chunk_id] = hit

        sorted_fused = sorted(fused, key=lambda cid: fused[cid], reverse=True)
        hits: List[SearchHit] = []

        for rank, cid in enumerate(sorted_fused[: query.limit], start=1):
            original = data[cid]
            hits.append(
                SearchHit(
                    chunk_id=original.chunk_id,
                    score=fused[cid],
                    rank=rank,
                    content=original.content,
                    header=original.header,
                    section_category=original.section_category,
                    metadata=dict(original.metadata),
                )
            )

        return hits
