import logging
from typing import Any, Dict, List, Optional

try:
    from qdrant_client.models import FieldCondition, Filter, MatchValue
except ImportError:
    FieldCondition = None  # type: ignore
    Filter = None  # type: ignore
    MatchValue = None  # type: ignore

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.vector_search.embedding import BGEM3Embedder, default_embedder
from ai_api.Retrieval.vector_search.vector_store import QdrantVectorStore, default_store

logger = logging.getLogger(__name__)


class DenseRetriever(BaseRetriever):
    """BGE-M3 dense semantic retriever backed by Qdrant."""

    def __init__(
        self,
        embedder: Optional[BGEM3Embedder] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        score_threshold: Optional[float] = None,
    ):
        self.embedder = embedder or default_embedder
        self.vector_store = vector_store or default_store
        self.score_threshold = score_threshold

    @property
    def name(self) -> str:
        return "dense"

    def search(self, query: SearchQuery) -> List[SearchHit]:
        vector, _ = self.embedder.encode_query(query.text)

        must = []
        if query.filter_dci is not None:
            must.append(FieldCondition(key="dci", match=MatchValue(value=query.filter_dci)))
        if query.filter_brand is not None:
            must.append(FieldCondition(key="brand", match=MatchValue(value=query.filter_brand)))
        if query.filter_category is not None:
            must.append(
                FieldCondition(key="section_category", match=MatchValue(value=query.filter_category))
            )
        if query.filter_source is not None:
            must.append(FieldCondition(key="source", match=MatchValue(value=query.filter_source)))

        q_filter = Filter(must=must) if must else None

        client = self.vector_store.get_client()
        query_kwargs: Dict[str, Any] = {
            "collection_name": self.vector_store.config.collection_name,
            "query": vector,
            "using": self.vector_store.embedding_config.dense_vector_name,
            "limit": query.limit,
            "query_filter": q_filter,
        }
        if self.score_threshold is not None:
            query_kwargs["score_threshold"] = self.score_threshold

        response = client.query_points(**query_kwargs)

        hits: List[SearchHit] = []
        for rank, point in enumerate(response.points, start=1):
            payload = point.payload or {}
            metadata: Dict[str, Any] = {
                "source": payload.get("source"),
                "brand": payload.get("brand"),
                "dci": payload.get("dci"),
            }
            if "file_name" in payload:
                metadata["file_name"] = payload.get("file_name")
            if "dossier" in payload:
                metadata["dossier"] = payload.get("dossier")

            hits.append(
                SearchHit(
                    payload.get("chunk_id", str(point.id)),
                    float(point.score or 0.0),
                    rank,
                    payload.get("content", ""),
                    payload.get("header", ""),
                    payload.get("section_category", "other"),
                    metadata,
                )
            )

        return hits
