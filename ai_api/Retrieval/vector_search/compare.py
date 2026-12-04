"""
Pharmeazor - Comparaison BM25 vs BGE-M3 Dense vs Hybride RRF
============================================================
Démontre la complémentarité entre la recherche lexicale (BM25),
la recherche sémantique vectorielle (BGE-M3 Dense) et leur fusion (RRF).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.base import BaseRetriever, SearchHit, SearchQuery
from ai_api.Retrieval.Hybrid_Search.rrf_fusion import RRFFusion
from ai_api.Retrieval.Keyword_Search.bm25_retrieval import BM25Retriever
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR, DrugChunk, chunk_corpus
from ai_api.Retrieval.vector_search import (
    BGEM3Embedder,
    QdrantVectorStore,
    default_embedder,
    default_store,
)


class KeywordSearchEngine(BaseRetriever):
    """Wrapper `BM25Retriever` pour comparaison directe sur un jeu de chunks."""

    def __init__(self, chunks: List[DrugChunk]):
        self.chunks = chunks
        self._bm25 = BM25Retriever()
        if chunks:
            self._bm25.index(chunks)

    @property
    def name(self) -> str:
        return self._bm25.name

    def search(self, query: SearchQuery | str, top_k: int = 3) -> Any:
        if isinstance(query, SearchQuery):
            return self._bm25.search(query)
        hits = self._bm25.search(SearchQuery(text=query, limit=top_k))
        by_id = {c.chunk_id: c for c in self.chunks}
        return [
            {"chunk": by_id[h.chunk_id], "score": round(h.score, 4), "rank": h.rank}
            for h in hits
            if h.chunk_id in by_id
        ]


class SemanticSearchEngine(BaseRetriever):
    """
    Recherche vectorielle BGE-M3 Dense.
    Utilise Qdrant via `DenseRetriever` si la collection existe, sinon calcule
    la similarité cosinus en mémoire sur les chunks fournis (mode démo/offline).
    """

    def __init__(
        self,
        chunks: List[DrugChunk],
        embedder: Optional[BGEM3Embedder] = None,
        store: Optional[QdrantVectorStore] = None,
    ):
        self.chunks = chunks
        self.embedder = embedder or default_embedder
        self.store = store or default_store
        self._cached_embeddings: Optional[List[List[float]]] = None

    @property
    def name(self) -> str:
        return "dense"

    def _ensure_embeddings(self) -> None:
        if self._cached_embeddings is not None:
            return
        texts = [c.text for c in self.chunks]
        out = self.embedder.encode(texts, return_dense=True, return_sparse=False)
        self._cached_embeddings = out.dense

    def search(self, query: SearchQuery | str, top_k: int = 3) -> Any:
        is_search_query = isinstance(query, SearchQuery)
        query_text = query.text if is_search_query else query
        limit = query.limit if is_search_query else top_k

        query_dense, _ = self.embedder.encode_query(query_text, return_sparse=False)
        self._ensure_embeddings()

        scored = []
        for i, chunk in enumerate(self.chunks):
            chunk_vec = self._cached_embeddings[i]  # type: ignore
            similarity = sum(q * c for q, c in zip(query_dense, chunk_vec))
            scored.append((chunk, float(similarity)))

        scored.sort(key=lambda item: item[1], reverse=True)
        top = scored[:limit]

        if is_search_query:
            return [
                SearchHit(
                    chunk_id=c.chunk_id,
                    score=score,
                    rank=rank,
                    content=c.content,
                    header=c.header,
                    section_category=c.metadata.get("section_category", "other"),
                    metadata={
                        "source": c.metadata.get("source"),
                        "brand": c.metadata.get("brand"),
                        "dci": c.metadata.get("dci"),
                    },
                )
                for rank, (c, score) in enumerate(top, start=1)
            ]

        return [{"chunk": c, "score": round(score, 4), "rank": rank} for rank, (c, score) in enumerate(top, start=1)]


def load_sample_chunks() -> List[DrugChunk]:
    """Charge les chunks officiels de Doliprane (01_paracetamol) depuis data/outputs_data."""
    if DEFAULT_DATA_DIR.exists():
        stream = chunk_corpus(DEFAULT_DATA_DIR, dossier="01_paracetamol", max_docs=1)
        chunks = list(stream)
        if chunks:
            return chunks

    return [
        DrugChunk(
            chunk_id="chk_anpp_41_indications",
            text="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | SOURCE: ANPP | SECTION: 4.1 Indications thérapeutiques]\n\nTraitement symptomatique des douleurs d'intensité légère à modérée et/ou des états fébriles, céphalées, états grippaux, douleurs dentaires, courbatures, règles douloureuses.",
            content="Traitement symptomatique des douleurs d'intensité légère à modérée et/ou des états fébriles, céphalées, états grippaux, douleurs dentaires, courbatures, règles douloureuses.",
            header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | SOURCE: ANPP | SECTION: 4.1 Indications thérapeutiques]",
            metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "section_category": "indications", "source": "anpp"},
        ),
        DrugChunk(
            chunk_id="chk_anpp_42_posologie",
            text="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | FORME: 1000 mg comprimé | SOURCE: ANPP | SECTION: 4.2 Posologie]\n\nCette présentation contient 1000 mg par comprimé : réservée à l'adulte et l'enfant à partir de 50 kg (environ 15 ans). La posologie usuelle est de 1 comprimé à renouveler au bout de 4 heures minimum. Ne pas dépasser 3000 mg par jour en règle générale, 4 g par jour uniquement sur avis médical.",
            content="Cette présentation contient 1000 mg par comprimé : réservée à l'adulte et l'enfant à partir de 50 kg (environ 15 ans). La posologie usuelle est de 1 comprimé à renouveler au bout de 4 heures minimum. Ne pas dépasser 3000 mg par jour en règle générale, 4 g par jour uniquement sur avis médical.",
            header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | FORME: 1000 mg comprimé | SOURCE: ANPP | SECTION: 4.2 Posologie]",
            metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "section_category": "posology", "source": "anpp"},
        ),
        DrugChunk(
            chunk_id="chk_anpp_43_contre_indications",
            text="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | SOURCE: ANPP | SECTION: 4.3 Contre-indications]\n\nHypersensibilité au principe actif ou à l'un des excipients. Insuffisance hépatocellulaire sévère (maladie grave du parenchyme hépatique).",
            content="Hypersensibilité au principe actif ou à l'un des excipients. Insuffisance hépatocellulaire sévère.",
            header="[MÉDICAMENT: DOLIPRANE | DCI: PARACÉTAMOL | SOURCE: ANPP | SECTION: 4.3 Contre-indications]",
            metadata={"brand": "DOLIPRANE", "dci": "PARACÉTAMOL", "section_category": "contraindications", "source": "anpp"},
        ),
    ]


def display_comparison_case(
    case_num: int,
    title: str,
    query: str,
    explanation: str,
    expected_category: str,
    kw_results: List[Dict[str, Any]],
    sem_results: List[Dict[str, Any]],
    hyb_results: Optional[List[SearchHit]] = None,
) -> None:
    """Affiche une comparaison côte à côte claire et formatée."""
    print("\n" + "=" * 80)
    print(f"CAS N°{case_num} : {title.upper()}")
    print("=" * 80)
    print(f"❓ QUESTION POSÉE : \"{query}\"")
    print(f"💡 PROBLÉMATIQUE : {explanation}")
    print(f"🎯 SECTION ATTENDUE : [{expected_category.upper()}]")
    print("-" * 80)

    print("\n[1] RECHERCHE LEXICALE (BM25) :")
    top_kw = kw_results[0] if kw_results else None
    if top_kw and top_kw["score"] > 0:
        chk = top_kw["chunk"]
        is_correct = chk.metadata.get("section_category") == expected_category
        icon = "✅ SUCCÈS" if is_correct else "⚠️ MAUVAIS PASSAGE"
        print(f"    {icon} (BM25 Score: {top_kw['score']:.4f}) | Section : {chk.metadata.get('section_category')}")
        print(f"    Extrait : \"{' '.join(chk.content.split())[:120]}...\"")
    else:
        print("    ❌ ÉCHEC : Aucun mot pertinent trouvé.")

    print("\n[2] RECHERCHE SÉMANTIQUE (BGE-M3 Dense) :")
    top_sem = sem_results[0] if sem_results else None
    if top_sem:
        chk = top_sem["chunk"]
        is_correct = chk.metadata.get("section_category") == expected_category
        icon = "✅ SUCCÈS" if is_correct else "⚠️ PASSAGE SECONDAIRE"
        print(f"    {icon} (Similarité Cosinus: {top_sem['score']:.4f}) | Section : {chk.metadata.get('section_category')}")
        print(f"    Extrait : \"{' '.join(chk.content.split())[:140]}...\"")
    else:
        print("    ❌ ÉCHEC : Aucun résultat sémantique.")

    if hyb_results is not None:
        print("\n[3] RECHERCHE HYBRIDE (BGE-M3 Dense + BM25 via RRF) :")
        top_hyb = hyb_results[0] if hyb_results else None
        if top_hyb:
            is_correct = top_hyb.section_category == expected_category
            icon = "✅ SUCCÈS" if is_correct else "⚠️ PASSAGE SECONDAIRE"
            print(f"    {icon} (RRF Score: {top_hyb.score:.4f}) | Section : {top_hyb.section_category}")
            print(f"    Extrait : \"{' '.join(top_hyb.content.split())[:140]}...\"")

    print("-" * 80)


def run_all_comparisons() -> None:
    """Exécute les 4 scénarios fondamentaux illustrant BM25 vs BGE-M3 Dense vs RRF."""
    print("=" * 80)
    print("PHARMEAZOR : COMPARAISON BM25 VS BGE-M3 DENSE VS HYBRIDE RRF")
    print("=" * 80)

    chunks = load_sample_chunks()
    print(f"Chargement de {len(chunks)} chunks médicaux pour le test...")

    kw_engine = KeywordSearchEngine(chunks)
    sem_engine = SemanticSearchEngine(chunks)
    hyb_engine = RRFFusion([sem_engine, kw_engine])

    scenarios = [
        (
            1,
            "Synonymes et Langage Patient (Mal de tête vs Céphalées)",
            "médicament pour soulager le mal de tête et la forte fièvre",
            "Le patient cherche 'mal de tête' et 'fièvre'. L'ANPP écrit 'céphalées' et 'états fébriles'.",
            "indications",
        ),
        (
            2,
            "Sécurité Clinique (Maladie du Foie vs Insuffisance Hépatocellulaire)",
            "est-ce que ce médicament est dangereux si le patient a une maladie grave du foie ?",
            "Le patient utilise 'foie'. Le RCP officiel écrit 'insuffisance hépatocellulaire sévère'.",
            "contraindications",
        ),
        (
            3,
            "Précision Numérique & Posologie Stricte (Dosage 1000 mg)",
            "Doliprane 1000 mg 50 kg 4 heures",
            "Requête très factuelle avec des chiffres stricts. BM25 est très précis ici.",
            "posology",
        ),
        (
            4,
            "Question Canonique Projet RCR N1-01 (Dose maximale & Seuil de poids)",
            "Chez un adulte de 60 kg, quelle est la dose journalière maximale de DOLIPRANE 1000 mg en règle générale, et dans quelle condition peut-on aller jusqu'à 4 g par jour ?",
            "Question d'évaluation complète du benchmark Pharmeazor v2.",
            "posology",
        ),
    ]

    for num, title, q, expl, cat in scenarios:
        display_comparison_case(
            case_num=num,
            title=title,
            query=q,
            explanation=expl,
            expected_category=cat,
            kw_results=kw_engine.search(q, top_k=2),
            sem_results=sem_engine.search(q, top_k=2),
            hyb_results=hyb_engine.search(SearchQuery(text=q, limit=2)),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Comparer BM25, BGE-M3 Dense et Hybride RRF")
    parser.add_argument("query", nargs="?", default=None, help="Question personnalisée à tester")
    args = parser.parse_args()

    if args.query:
        chunks = load_sample_chunks()
        kw_engine = KeywordSearchEngine(chunks)
        sem_engine = SemanticSearchEngine(chunks)
        hyb_engine = RRFFusion([sem_engine, kw_engine])

        display_comparison_case(
            case_num=1,
            title="Question Personnalisée",
            query=args.query,
            explanation="Comparaison directe de votre requête en BM25 vs BGE-M3 Dense vs Hybride RRF.",
            expected_category="posology",
            kw_results=kw_engine.search(args.query, top_k=2),
            sem_results=sem_engine.search(args.query, top_k=2),
            hyb_results=hyb_engine.search(SearchQuery(text=args.query, limit=2)),
        )
    else:
        run_all_comparisons()


if __name__ == "__main__":
    main()
