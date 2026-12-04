from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.vector_search.chunking import DrugChunk

try:
    import bm25s  # type: ignore

    _BM25S_AVAILABLE = True
except ImportError:
    bm25s = None  # type: ignore
    _BM25S_AVAILABLE = False

logger = logging.getLogger(__name__)

DEFAULT_BM25_INDEX_DIR = Path(__file__).resolve().parent / "index"

FRENCH_STOPWORDS = {
    "au", "aux", "avec", "ce", "ces", "dans", "de", "des", "du", "elle", "en",
    "et", "eux", "il", "ils", "je", "la", "le", "les", "leur", "lui", "ma",
    "mais", "me", "même", "mes", "moi", "mon", "ne", "nos", "notre", "nous",
    "on", "ou", "par", "pas", "pour", "qu", "que", "qui", "sa", "se", "ses",
    "son", "sur", "ta", "te", "tes", "toi", "ton", "tu", "un", "une", "vos",
    "votre", "vous", "c", "d", "j", "l", "à", "m", "n", "s", "t", "y",
    "été", "étée", "étées", "étés", "étant", "suis", "es", "est", "sommes",
    "êtes", "sont", "serai", "seras", "sera", "serons", "serez", "seront",
    "serais", "serait", "serions", "seriez", "seraient", "étais", "était",
    "étions", "étiez", "étaient", "fus", "fut", "fûmes", "fûtes", "furent",
    "sois", "soit", "soyons", "soyez", "soient", "fusse", "fusses", "fût",
    "fussions", "fussiez", "fussent", "ayant", "eu", "eue", "eues", "eus",
    "ai", "as", "avons", "avez", "ont", "aurai", "auras", "aura", "aurons",
    "aurez", "auront", "aurais", "aurait", "aurions", "auriez", "auraient",
    "avais", "avait", "avions", "aviez", "avaient", "eut", "eûmes", "eûtes",
    "eurent", "aie", "aies", "ait", "ayons", "ayez", "aient", "eusse",
    "eusses", "eût", "eussions", "eussiez", "eussent",
}


@dataclass
class BM25Config:
    """Configuration for BM25 lexical retrieval."""

    k1: float = 1.5
    b: float = 0.75
    stopwords: Optional[str] = "fr"
    include_header: bool = True
    index_dir: Optional[str] = None


def _tokenize_fallback(text: str, stopwords: Optional[str] = "fr") -> List[str]:
    tokens = re.findall(r"[a-zA-ZÀ-ÿ0-9]+", text.lower())
    if stopwords == "fr":
        return [t for t in tokens if t not in FRENCH_STOPWORDS]
    return tokens


class _PurePythonBM25:
    """Lightweight Okapi BM25 fallback when `bm25s` is not installed."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._doc_freqs: Dict[str, int] = {}
        self._doc_tfs: List[Counter[str]] = []
        self._doc_lens: List[int] = []
        self._avgdl: float = 0.0
        self._n_docs: int = 0

    def index(self, corpus_tokens: Sequence[Sequence[str]]) -> None:
        self._doc_freqs = {}
        self._doc_tfs = []
        self._doc_lens = []
        self._n_docs = len(corpus_tokens)

        for tokens in corpus_tokens:
            tf = Counter(tokens)
            self._doc_tfs.append(tf)
            self._doc_lens.append(len(tokens))
            for term in tf:
                self._doc_freqs[term] = self._doc_freqs.get(term, 0) + 1

        self._avgdl = (sum(self._doc_lens) / self._n_docs) if self._n_docs > 0 else 0.0

    def retrieve(
        self, query_tokens: Sequence[Sequence[str]], k: int
    ) -> Tuple[List[List[int]], List[List[float]]]:
        if self._n_docs == 0:
            return [[]], [[]]

        q_terms = query_tokens[0] if query_tokens else []
        scores: List[Tuple[int, float]] = []
        avgdl = self._avgdl if self._avgdl > 0 else 1.0

        for idx in range(self._n_docs):
            tf_map = self._doc_tfs[idx]
            dl = self._doc_lens[idx]
            score = 0.0
            for term in q_terms:
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                df = self._doc_freqs.get(term, 0)
                idf = math.log((self._n_docs - df + 0.5) / (df + 0.5) + 1.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / avgdl))
                score += idf * ((tf * (self.k1 + 1.0)) / denom)
            scores.append((idx, score))

        scores.sort(key=lambda item: item[1], reverse=True)
        top = scores[:k]
        return [[idx for idx, _ in top]], [[sc for _, sc in top]]


class BM25Retriever(BaseRetriever):
    """BM25 lexical keyword retriever implementing `BaseRetriever`."""

    def __init__(
        self,
        k1: Optional[float] = None,
        b: Optional[float] = None,
        config: Optional[BM25Config] = None,
    ):
        self.config = config or BM25Config()
        if k1 is not None:
            self.config.k1 = k1
        if b is not None:
            self.config.b = b
        self.k1 = self.config.k1
        self.b = self.config.b
        self._retriever: Any = None
        self._chunks: List[DrugChunk] = []
        self._backend = "bm25s" if _BM25S_AVAILABLE else "python"

    @property
    def name(self) -> str:
        return "bm25"

    @property
    def is_indexed(self) -> bool:
        return self._retriever is not None and len(self._chunks) > 0

    def _chunk_text(self, chunk: DrugChunk) -> str:
        if self.config.include_header and chunk.header:
            return chunk.text or f"{chunk.header}\n\n{chunk.content}"
        return chunk.content

    def index(self, chunks: Sequence[DrugChunk]) -> None:
        chunk_list = list(chunks)
        if not chunk_list:
            raise ValueError("Chunks list Empty")
        self._chunks = chunk_list
        texts = [self._chunk_text(c) for c in self._chunks]

        if _BM25S_AVAILABLE:
            corpus_tokens = bm25s.tokenize(
                texts,
                stopwords=self.config.stopwords,
                stemmer=None,
                show_progress=False,
            )
            retriever = bm25s.BM25(k1=self.k1, b=self.b)
            retriever.index(corpus_tokens)
            self._retriever = retriever
            self._backend = "bm25s"
        else:
            logger.info("`bm25s` not installed; using built-in Okapi BM25 fallback.")
            corpus_tokens = [
                _tokenize_fallback(t, stopwords=self.config.stopwords) for t in texts
            ]
            retriever = _PurePythonBM25(k1=self.k1, b=self.b)
            retriever.index(corpus_tokens)
            self._retriever = retriever
            self._backend = "python"

        logger.info("Indexed %d chunks in BM25Retriever (%s)", len(self._chunks), self._backend)

    def save(self, directory: Optional[Union[str, Path]] = None) -> Path:
        """Persist BM25 chunks (and native `bm25s` index if available) to disk."""
        if not self.is_indexed:
            raise RuntimeError("Cannot save BM25 index before calling index().")

        target = Path(directory or self.config.index_dir or DEFAULT_BM25_INDEX_DIR)
        target.mkdir(parents=True, exist_ok=True)

        chunks_file = target / "chunks.jsonl"
        with open(chunks_file, "w", encoding="utf-8") as f:
            for chunk in self._chunks:
                f.write(chunk.to_json() + "\n")

        meta_file = target / "bm25_meta.json"
        meta_file.write_text(
            json.dumps(
                {
                    "k1": self.k1,
                    "b": self.b,
                    "stopwords": self.config.stopwords,
                    "include_header": self.config.include_header,
                    "chunk_count": len(self._chunks),
                    "backend": self._backend,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        if _BM25S_AVAILABLE and self._backend == "bm25s" and hasattr(self._retriever, "save"):
            self._retriever.save(str(target / "bm25s_index"))

        logger.info("Saved BM25 index (%d chunks) to %s", len(self._chunks), target)
        return target

    @classmethod
    def load(
        cls,
        directory: Optional[Union[str, Path]] = None,
        config: Optional[BM25Config] = None,
    ) -> BM25Retriever:
        """Load a persisted BM25 index from disk."""
        target = Path(directory or (config.index_dir if config else None) or DEFAULT_BM25_INDEX_DIR)
        chunks_file = target / "chunks.jsonl"
        if not chunks_file.exists():
            raise FileNotFoundError(f"BM25 chunks file not found: {chunks_file}")

        meta_file = target / "bm25_meta.json"
        cfg = config or BM25Config()
        if meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if config is None:
                cfg = BM25Config(
                    k1=float(meta.get("k1", 1.5)),
                    b=float(meta.get("b", 0.75)),
                    stopwords=meta.get("stopwords", "fr"),
                    include_header=bool(meta.get("include_header", True)),
                    index_dir=str(target),
                )

        chunks: List[DrugChunk] = []
        with open(chunks_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                chunks.append(
                    DrugChunk(
                        chunk_id=row["chunk_id"],
                        text=row["text"],
                        content=row["content"],
                        header=row.get("header", ""),
                        metadata=row.get("metadata", {}),
                    )
                )

        instance = cls(config=cfg)
        bm25s_dir = target / "bm25s_index"
        if _BM25S_AVAILABLE and bm25s_dir.exists():
            instance._chunks = chunks
            instance._retriever = bm25s.BM25.load(str(bm25s_dir), load_corpus=False)
            instance._backend = "bm25s"
            logger.info("Loaded bm25s index (%d chunks) from %s", len(chunks), target)
        else:
            instance.index(chunks)
        return instance

    def search(self, query: SearchQuery) -> List[SearchHit]:
        if self._retriever is None:
            raise RuntimeError("There is no indexed data")

        if _BM25S_AVAILABLE and self._backend == "bm25s":
            query_tokens = bm25s.tokenize(
                [query.text],
                stopwords=self.config.stopwords,
                stemmer=None,
                show_progress=False,
            )
        else:
            query_tokens = [_tokenize_fallback(query.text, stopwords=self.config.stopwords)]

        # When filters are set, score all indexed chunks so rare/filtered drugs are never dropped.
        fetch_k = len(self._chunks) if self._has_filters(query) else min(query.limit, len(self._chunks))
        if fetch_k == 0:
            return []

        results, scores = self._retriever.retrieve(query_tokens, k=fetch_k)

        hits: List[SearchHit] = []
        seen_chunk_ids = set()
        for idx, score in zip(results[0], scores[0]):
            chunk = self._chunks[int(idx)]
            if chunk.chunk_id in seen_chunk_ids:
                continue
            if not self._passes_filters(chunk, query):
                continue
            seen_chunk_ids.add(chunk.chunk_id)

            md = chunk.metadata or {}
            hits.append(
                SearchHit(
                    chunk_id=chunk.chunk_id,
                    score=float(score),
                    rank=len(hits) + 1,
                    content=chunk.content,
                    header=chunk.header,
                    section_category=md.get("section_category", "other"),
                    metadata={
                        "source": md.get("source"),
                        "brand": md.get("brand"),
                        "dci": md.get("dci"),
                        "file_name": md.get("file_name"),
                        "dossier": md.get("dossier"),
                    },
                )
            )
            if len(hits) >= query.limit:
                break

        return hits

    def _has_filters(self, query: SearchQuery) -> bool:
        return any(
            [
                query.filter_dci is not None,
                query.filter_category is not None,
                query.filter_source is not None,
                query.filter_brand is not None,
            ]
        )

    def _passes_filters(self, chunk: DrugChunk, query: SearchQuery) -> bool:
        md = chunk.metadata or {}

        if query.filter_dci is not None and md.get("dci") != query.filter_dci:
            return False
        if (
            query.filter_category is not None
            and md.get("section_category") != query.filter_category
        ):
            return False
        if query.filter_source is not None and md.get("source") != query.filter_source:
            return False
        if query.filter_brand is not None and md.get("brand") != query.filter_brand:
            return False

        return True
