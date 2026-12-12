"""
Pharmeazor RAG System - Qdrant Vector Store Manager
===================================================
Manages Qdrant dual-vector collections (Dense + Sparse), index provisioning,
point conversions, and batch upserts.
"""

from __future__ import annotations

import atexit
import logging
import os
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger(__name__)

# Ensure project root in path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.vector_search.chunking import DrugChunk
from ai_api.Retrieval.vector_search.embedding import EmbeddingConfig

# Optional Qdrant dependency with safe dataclass stand-ins
_QDRANT_AVAILABLE = False

try:
    from qdrant_client import QdrantClient  # type: ignore
    from qdrant_client.models import (  # type: ignore
        Distance,
        PayloadSchemaType,
        PointStruct,
        SparseIndexParams,
        SparseVector,
        SparseVectorParams,
        VectorParams,
    )
    _QDRANT_AVAILABLE = True
except ImportError:
    _QDRANT_AVAILABLE = False
    QdrantClient = None  # type: ignore

    @dataclass
    class SparseVector:  # type: ignore
        indices: List[int]
        values: List[float]

    @dataclass
    class PointStruct:  # type: ignore
        id: Any
        vector: Any
        payload: Dict[str, Any]

    class Distance:  # type: ignore
        COSINE = "Cosine"
        EUCLID = "Euclid"
        DOT = "Dot"

    @dataclass
    class VectorParams:  # type: ignore
        size: int
        distance: Any

    @dataclass
    class SparseIndexParams:  # type: ignore
        on_disk: bool = True

    @dataclass
    class SparseVectorParams:  # type: ignore
        index: Optional[Any] = None

    class PayloadSchemaType:  # type: ignore
        KEYWORD = "keyword"
        INTEGER = "integer"
        FLOAT = "float"
        TEXT = "text"


DEFAULT_LOCAL_STORAGE_DIR = Path(__file__).resolve().parent / "qdrant" / "storage"

_CLIENT_LOCK = threading.RLock()
_SHARED_LOCAL_CLIENTS: Dict[Path, Any] = {}


@dataclass
class QdrantConfig:
    """Configuration for connecting to and provisioning Qdrant."""
    mode: Literal["server", "local"] = "local"  # Explicit mode: never silently falls back
    url: str = "http://127.0.0.1:6333"          # Qdrant REST URL (used when mode == "server")
    grpc_port: int = 6334                       # Qdrant gRPC port
    api_key: Optional[str] = None               # API key for Qdrant Cloud or protected instances
    path: Optional[str] = None                  # Embedded on-disk storage path (used when mode == "local")
    collection_name: str = "pharmeazor_monographs"
    timeout: float = 30.0                       # Timeout in seconds for HTTP/gRPC requests
    prefer_grpc: bool = False                   # Use gRPC for high-throughput bulk insertions
    on_disk_payload: bool = True                # Keep payloads on disk to reduce RAM consumption

    @classmethod
    def from_env(cls) -> "QdrantConfig":
        """Build QdrantConfig from environment variables without silent mode fallback."""
        env_url = os.getenv("QDRANT_URL", "").strip()
        env_path = os.getenv("QDRANT_PATH", "").strip() or None
        env_mode = os.getenv("QDRANT_MODE", "").strip().lower()
        env_collection = os.getenv("QDRANT_COLLECTION", "").strip() or "pharmeazor_monographs"
        env_api_key = os.getenv("QDRANT_API_KEY", "").strip() or None

        if env_mode:
            if env_mode not in ("server", "local"):
                raise ValueError(
                    f"Invalid QDRANT_MODE='{env_mode}'. Expected 'server' or 'local'."
                )
            resolved_mode: Literal["server", "local"] = env_mode  # type: ignore[assignment]
        elif env_url:
            resolved_mode = "server"
        else:
            resolved_mode = "local"

        return cls(
            mode=resolved_mode,
            url=env_url or "http://127.0.0.1:6333",
            api_key=env_api_key,
            path=env_path,
            collection_name=env_collection,
        )


def chunk_id_to_uuid(chunk_id: str) -> str:
    """
    Deterministically transforms any arbitrary string `chunk_id` into a valid RFC-4122
    UUID string (UUIDv5) required by Qdrant.
    Guarantees idempotent upserts: re-indexing the same chunk updates the exact same record.
    """
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, chunk_id))


class QdrantVectorStore:
    """
    Manages Qdrant collections, index provisioning, and batch upserting.
    """

    def __init__(
        self,
        config: Optional[QdrantConfig] = None,
        embedding_config: Optional[EmbeddingConfig] = None,
        client: Optional[Any] = None,
    ):
        self.config = config or QdrantConfig.from_env()
        self.embedding_config = embedding_config or EmbeddingConfig()
        self._client = client

    def _resolve_local_path(self) -> Path:
        if self.config.path:
            return Path(self.config.path).resolve()
        return DEFAULT_LOCAL_STORAGE_DIR.resolve()

    def get_client(self) -> Any:
        """Initializes or returns the active QdrantClient instance (thread-safe)."""
        if self._client is not None:
            return self._client

        with _CLIENT_LOCK:
            if self._client is not None:
                return self._client

            if not _QDRANT_AVAILABLE:
                raise ImportError(
                    "The `qdrant-client` package is not installed. "
                    "Install it with: pip install qdrant-client"
                )

            if self.config.mode == "server":
                logger.info("Connecting to Qdrant server at: %s", self.config.url)
                try:
                    client = QdrantClient(
                        url=self.config.url,
                        api_key=self.config.api_key,
                        timeout=self.config.timeout,
                        prefer_grpc=self.config.prefer_grpc,
                    )
                    client.get_collections()
                except Exception as e:
                    raise ConnectionError(
                        f"Qdrant server at '{self.config.url}' is unreachable ({e}). "
                        "Start the Qdrant server (e.g. Docker on port 6333) or explicitly "
                        "set QDRANT_MODE=local to use embedded local storage."
                    ) from e
                self._client = client
                return self._client

            # Explicit local embedded mode: share one QdrantClient per storage path in this process
            local_path = self._resolve_local_path()
            if local_path in _SHARED_LOCAL_CLIENTS:
                self._client = _SHARED_LOCAL_CLIENTS[local_path]
                return self._client

            local_path.mkdir(parents=True, exist_ok=True)
            logger.info("Connecting to shared embedded Qdrant storage at: %s", local_path)
            try:
                client = QdrantClient(path=str(local_path))
            except Exception as e:
                raise RuntimeError(
                    f"Failed to open Qdrant local storage at '{local_path}': {e}. "
                    "Only one OS process can access local Qdrant storage at a time. "
                    "Stop other Python/uvicorn processes using this folder, or run a "
                    "dedicated Qdrant server (QDRANT_MODE=server) for concurrent access."
                ) from e

            _SHARED_LOCAL_CLIENTS[local_path] = client
            self._client = client
            return self._client

    def close(self) -> None:
        """Release this store's client reference (closes shared local client if registered)."""
        with _CLIENT_LOCK:
            if self._client is None:
                return
            for path, cached in list(_SHARED_LOCAL_CLIENTS.items()):
                if cached is self._client:
                    try:
                        cached.close()
                    except Exception:
                        pass
                    _SHARED_LOCAL_CLIENTS.pop(path, None)
            self._client = None

    def collection_exists(self, collection_name: Optional[str] = None) -> bool:
        """Checks if a collection exists in Qdrant."""
        client = self.get_client()
        target = collection_name or self.config.collection_name
        return client.collection_exists(target)

    def init_collection(
        self,
        collection_name: Optional[str] = None,
        force_recreate: bool = False,
    ) -> bool:
        """
        Provisions a Qdrant collection configured for BGE-M3 hybrid retrieval:
        - Named dense vector ('dense') with 1024 dims and Cosine distance.
        - Named sparse vector ('sparse') for lexical token weights.
        - Indexed payload fields for fast clinical filtering.
        """
        client = self.get_client()
        target = collection_name or self.config.collection_name

        if client.collection_exists(target):
            if force_recreate:
                logger.warning("Deleting existing Qdrant collection '%s' for recreation...", target)
                client.delete_collection(target)
            else:
                logger.info("Collection '%s' already exists in Qdrant. Skipping creation.", target)
                return True

        logger.info(
            "Creating Qdrant collection '%s' (Dense 1024-d%s)...",
            target,
            " + Sparse vectors" if self.embedding_config.return_sparse else " only; BM25 handles lexical search",
        )

        vectors_config = {
            self.embedding_config.dense_vector_name: VectorParams(
                size=self.embedding_config.dense_dim,
                distance=Distance.COSINE,
            )
        }

        create_kwargs: Dict[str, Any] = {
            "collection_name": target,
            "vectors_config": vectors_config,
        }
        if self.embedding_config.return_sparse:
            create_kwargs["sparse_vectors_config"] = {
                self.embedding_config.sparse_vector_name: SparseVectorParams(
                    index=SparseIndexParams(on_disk=self.config.on_disk_payload)
                )
            }

        client.create_collection(**create_kwargs)

        # Provision payload indexes for rapid metadata filtering
        filter_indexes = [
            ("dci", PayloadSchemaType.KEYWORD),
            ("brand", PayloadSchemaType.KEYWORD),
            ("source", PayloadSchemaType.KEYWORD),
            ("section_category", PayloadSchemaType.KEYWORD),
            ("doc_type", PayloadSchemaType.KEYWORD),
            ("source_priority", PayloadSchemaType.INTEGER),
            ("dossier", PayloadSchemaType.KEYWORD),
        ]

        for field_name, field_schema in filter_indexes:
            try:
                client.create_payload_index(
                    collection_name=target,
                    field_name=field_name,
                    field_schema=field_schema,
                )
            except Exception as e:
                logger.debug("Payload index note for '%s': %s", field_name, e)

        logger.info("Successfully provisioned collection '%s'.", target)
        return True

    def build_qdrant_point(
        self,
        chunk: DrugChunk,
        dense_vec: List[float],
        sparse_vec: Optional[Dict[int, float]] = None,
    ) -> Any:
        """
        Constructs a Qdrant `PointStruct` from a `DrugChunk`:
        - Point ID: Deterministic RFC-4122 UUIDv5 derived from `chunk.chunk_id`.
        - Vectors: Named dict with 'dense' vector and 'sparse' SparseVector.
        - Payload: Full structured clinical metadata + chunk texts.
        """
        point_id = chunk_id_to_uuid(chunk.chunk_id)

        vectors: Dict[str, Any] = {
            self.embedding_config.dense_vector_name: dense_vec
        }

        if sparse_vec and len(sparse_vec) > 0:
            indices = list(sparse_vec.keys())
            values = list(sparse_vec.values())
            vectors[self.embedding_config.sparse_vector_name] = SparseVector(
                indices=indices,
                values=values,
            )

        payload = {
            "chunk_id": chunk.chunk_id,
            "text": chunk.text,
            "content": chunk.content,
            "header": chunk.header,
            **chunk.metadata,
        }

        return PointStruct(
            id=point_id,
            vector=vectors,
            payload=payload,
        )

    def upsert_points(
        self,
        points: List[Any],
        collection_name: Optional[str] = None,
        batch_size: int = 100,
    ) -> int:
        """
        Upserts a list of PointStruct points into Qdrant in batches.
        """
        if not points:
            return 0

        client = self.get_client()
        target = collection_name or self.config.collection_name

        total = len(points)
        for i in range(0, total, batch_size):
            batch = points[i : i + batch_size]
            client.upsert(collection_name=target, points=batch)

        logger.info("Upserted %d points to Qdrant collection '%s'.", total, target)
        return total

    def get_existing_point_ids(
        self,
        collection_name: Optional[str] = None,
        page_size: int = 1000,
    ) -> set[str]:
        """Returns the set of point IDs currently stored in the Qdrant collection."""
        client = self.get_client()
        target = collection_name or self.config.collection_name
        existing_ids: set[str] = set()
        offset = None

        while True:
            records, next_offset = client.scroll(
                collection_name=target,
                limit=page_size,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            for rec in records:
                existing_ids.add(str(rec.id))
            if next_offset is None:
                break
            offset = next_offset

        return existing_ids


def close_all_clients() -> None:
    """Close all shared embedded QdrantClient instances cleanly."""
    with _CLIENT_LOCK:
        for path, client in list(_SHARED_LOCAL_CLIENTS.items()):
            try:
                client.close()
            except Exception as e:
                logger.debug("Error closing Qdrant client for %s: %s", path, e)
            _SHARED_LOCAL_CLIENTS.pop(path, None)


atexit.register(close_all_clients)

default_store = QdrantVectorStore()
