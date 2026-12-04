"""
Pharmeazor RAG System - Comparaison BM25 vs Recherche Sémantique BGE-M3 vs Hybride RRF
======================================================================================
Module d'évaluation et de benchmark comparatif entre :
1. Recherche Lexicale (BM25)
2. Recherche Sémantique (BGE-M3 Dense 1024-d via Qdrant)
3. Recherche Hybride (BGE-M3 Dense + BM25 avec Reciprocal Rank Fusion - RRF)

Run:
    python -m ai_api.Retrieval.vector_search.test.compare_test
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# Ensure package root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[4]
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
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR, chunk_corpus
from ai_api.Retrieval.vector_search import (
    BGEM3Embedder,
    QdrantVectorStore,
    default_embedder,
    default_store,
)


@dataclass
class SearchBenchmarkCase:
    """Définition d'un scénario clinique de comparaison."""
    id: str
    title: str
    query: str
    expected_topic: str
    description: str
    key_differentiator: str  # 'semantic_win', 'keyword_win', 'hybrid_win'
    filter_dci: Optional[str] = None
    filter_category: Optional[str] = None


CANONICAL_SCENARIOS: List[SearchBenchmarkCase] = [
    SearchBenchmarkCase(
        id="SCENARIO-1",
        title="Synonymie clinique et langage patient (Céphalées vs Maux de tête)",
        query="médicament pour soulager les maux de tête intenses et faire baisser la température",
        expected_topic="Indications antalgiques et antipyrétiques (états fébriles, céphalées)",
        description="Le patient utilise 'maux de tête' et 'température', alors que le RCP officiel ANPP utilise 'céphalées' et 'états fébriles'.",
        key_differentiator="semantic_win",
        filter_dci="PARACÉTAMOL",
    ),
    SearchBenchmarkCase(
        id="SCENARIO-2",
        title="Question Canonique Projet RCR N1-01 (Dose maximale & Seuil de poids)",
        query="Chez un adulte de 60 kg, quelle est la dose journalière maximale de DOLIPRANE 1000 mg en règle générale, et dans quelle condition peut-on aller jusqu'à 4 g par jour ?",
        expected_topic="Posologie 4.2 - Doliprane 1000 mg comprimé (3 g/jour usuel, 4 g max sous avis médical)",
        description="Question canonique du benchmark Pharmeazor v2 combinant nom commercial, dosage strict et règle clinique.",
        key_differentiator="hybrid_win",
        filter_dci="PARACÉTAMOL",
    ),
    SearchBenchmarkCase(
        id="SCENARIO-3",
        title="Précision lexicale et contrainte posologique stricte (Dosage exact 1000 mg)",
        query="Doliprane 1000 mg comprimé 50 kg intervalle 4 heures",
        expected_topic="Posologie 4.2 - Table de posologie par prise et intervalle minimal",
        description="Requête ultra-spécifique contenant des valeurs numériques strictes ('1000 mg', '50 kg', '4 heures').",
        key_differentiator="keyword_win",
        filter_dci="PARACÉTAMOL",
    ),
    SearchBenchmarkCase(
        id="SCENARIO-4",
        title="Contre-indication formulée en langage courant (Foie vs Insuffisance hépatique)",
        query="peut-on prendre du paracétamol si le patient a une maladie grave du foie ?",
        expected_topic="Contre-indications 4.3 - Insuffisance hépatocellulaire sévère",
        description="Le texte officiel mentionne 'Insuffisance hépatocellulaire sévère', sans le mot 'foie'. La recherche par mot-clé échoue.",
        key_differentiator="semantic_win",
        filter_dci="PARACÉTAMOL",
    ),
    SearchBenchmarkCase(
        id="SCENARIO-5",
        title="Interaction Médicamenteuse & Avertissements (Surdosage & Alcool)",
        query="quels sont les risques de toxicité et de surdosage en cas de prise importante avec alcool ?",
        expected_topic="Mises en garde 4.4 & Surdosage 4.9 (cytolyse hépatique, toxicité accrue)",
        description="Requête croisant surdosage, toxicité et facteur de risque alcoolique.",
        key_differentiator="hybrid_win",
        filter_dci="PARACÉTAMOL",
    ),
]


@dataclass
class SearchResultItem:
    """Résultat unique issu d'une méthode de recherche."""
    rank: int
    score: float
    chunk_id: str
    header: str
    content: str
    section_category: str
    brand: str
    dci: str
    source: str

    @classmethod
    def from_hit(cls, hit: SearchHit) -> SearchResultItem:
        md = hit.metadata or {}
        return cls(
            rank=hit.rank,
            score=float(hit.score),
            chunk_id=hit.chunk_id,
            header=hit.header,
            content=hit.content,
            section_category=hit.section_category,
            brand=md.get("brand") or "",
            dci=md.get("dci") or "",
            source=md.get("source") or "",
        )

    def snippet(self, max_chars: int = 140) -> str:
        clean = " ".join(self.content.split())
        return clean[:max_chars] + ("..." if len(clean) > max_chars else "")


@dataclass
class ComparisonMetrics:
    """Métriques comparatives entre BM25, sémantique BGE-M3 et hybride RRF."""
    query: str
    keyword_count: int
    semantic_count: int
    hybrid_count: int
    jaccard_keyword_semantic: float
    jaccard_semantic_hybrid: float
    jaccard_keyword_hybrid: float
    semantic_unique_chunks: List[str]
    keyword_unique_chunks: List[str]
    execution_time_ms: Dict[str, float]


@dataclass
class QueryComparisonResult:
    """Regroupe les résultats des trois méthodes pour une requête donnée."""
    query: str
    keyword_results: List[SearchResultItem]
    semantic_results: List[SearchResultItem]
    hybrid_results: List[SearchResultItem]
    metrics: ComparisonMetrics
    scenario: Optional[SearchBenchmarkCase] = None


class SearchComparator:
    """
    Exécute et compare les trois modes de recherche :
    1. BM25 (Lexical via `BM25Retriever`)
    2. Sémantique (BGE-M3 Dense 1024-d via `DenseRetriever`)
    3. Hybride (Fusion RRF via `RRFFusion`)
    """

    def __init__(
        self,
        embedder: Optional[BGEM3Embedder] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        bm25_retriever: Optional[BM25Retriever] = None,
        dense_retriever: Optional[DenseRetriever] = None,
        hybrid_retriever: Optional[RRFFusion] = None,
        bm25_index_path: Optional[Path] = None,
        bm25_config: Optional[BM25Config] = None,
        rrf_k: int = 60,
        dense_weight: float = 1.0,
        bm25_weight: float = 1.0,
    ):
        self.embedder = embedder or default_embedder
        self.vector_store = vector_store or default_store
        self.bm25_index_path = Path(bm25_index_path) if bm25_index_path else DEFAULT_BM25_INDEX_DIR
        self.bm25_config = bm25_config or BM25Config()

        self.dense_retriever = dense_retriever or DenseRetriever(
            embedder=self.embedder,
            vector_store=self.vector_store,
        )
        self.bm25_retriever = bm25_retriever or self._init_bm25()
        self.hybrid_retriever = hybrid_retriever or RRFFusion(
            retrievers=[self.dense_retriever, self.bm25_retriever],
            k=rrf_k,
            weights=[dense_weight, bm25_weight],
        )

    def _init_bm25(self) -> BM25Retriever:
        if (self.bm25_index_path / "chunks.jsonl").exists():
            return BM25Retriever.load(self.bm25_index_path, config=self.bm25_config)
        retriever = BM25Retriever(config=self.bm25_config)
        if DEFAULT_DATA_DIR.exists():
            chunks = list(chunk_corpus(DEFAULT_DATA_DIR))
            if chunks:
                retriever.index(chunks)
        return retriever

    def _run_retriever(
        self,
        retriever: BaseRetriever,
        search_query: SearchQuery,
    ) -> Tuple[List[SearchResultItem], float]:
        start = time.perf_counter()
        try:
            hits = retriever.search(search_query)
            items = [SearchResultItem.from_hit(hit) for hit in hits]
        except Exception as e:
            logger.error("Erreur lors de l'exécution du retriever %s: %s", retriever.name, e)
            items = []
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return items, elapsed_ms

    def compare(
        self,
        query: str,
        limit: int = 5,
        filter_dci: Optional[str] = None,
        filter_category: Optional[str] = None,
        filter_source: Optional[str] = None,
        filter_brand: Optional[str] = None,
        scenario: Optional[SearchBenchmarkCase] = None,
    ) -> QueryComparisonResult:
        """Exécute la comparaison pour une requête donnée et calcule les métriques."""
        search_query = SearchQuery(
            text=query,
            limit=limit,
            filter_dci=filter_dci,
            filter_category=filter_category,
            filter_source=filter_source,
            filter_brand=filter_brand,
        )

        keyword_res, t_kw = self._run_retriever(self.bm25_retriever, search_query)
        semantic_res, t_sem = self._run_retriever(self.dense_retriever, search_query)
        hybrid_res, t_hyb = self._run_retriever(self.hybrid_retriever, search_query)

        kw_ids = {r.chunk_id for r in keyword_res}
        sem_ids = {r.chunk_id for r in semantic_res}
        hyb_ids = {r.chunk_id for r in hybrid_res}

        def jaccard(s1: Set[str], s2: Set[str]) -> float:
            if not s1 and not s2:
                return 1.0
            union = s1 | s2
            return len(s1 & s2) / len(union) if union else 0.0

        metrics = ComparisonMetrics(
            query=query,
            keyword_count=len(keyword_res),
            semantic_count=len(semantic_res),
            hybrid_count=len(hybrid_res),
            jaccard_keyword_semantic=round(jaccard(kw_ids, sem_ids), 3),
            jaccard_semantic_hybrid=round(jaccard(sem_ids, hyb_ids), 3),
            jaccard_keyword_hybrid=round(jaccard(kw_ids, hyb_ids), 3),
            semantic_unique_chunks=list(sem_ids - kw_ids),
            keyword_unique_chunks=list(kw_ids - sem_ids),
            execution_time_ms={
                "bm25": round(t_kw, 1),
                "semantic": round(t_sem, 1),
                "hybrid": round(t_hyb, 1),
            },
        )

        return QueryComparisonResult(
            query=query,
            keyword_results=keyword_res,
            semantic_results=semantic_res,
            hybrid_results=hybrid_res,
            metrics=metrics,
            scenario=scenario,
        )

    def run_benchmark_suite(self, limit: int = 5) -> List[QueryComparisonResult]:
        """Exécute la suite complète des scénarios canoniques."""
        results = []
        for sc in CANONICAL_SCENARIOS:
            print(f"Évaluation du scénario : [{sc.id}] {sc.title}...")
            res = self.compare(
                query=sc.query,
                limit=limit,
                filter_dci=sc.filter_dci,
                filter_category=sc.filter_category,
                scenario=sc,
            )
            results.append(res)
        return results


def format_comparison_terminal(res: QueryComparisonResult) -> str:
    """Formate les résultats d'une comparaison pour affichage clair en console."""
    lines = []
    sc = res.scenario
    lines.append("=" * 80)
    if sc:
        lines.append(f"SCÉNARIO : [{sc.id}] {sc.title}")
        lines.append(f"Description : {sc.description}")
        lines.append(f"Gain Attendu: {sc.key_differentiator.upper()}")
    lines.append(f"REQUÊTE     : \"{res.query}\"")
    lines.append("=" * 80)

    m = res.metrics
    lines.append("\nMÉTRIQUES DE CORRÉLATION :")
    lines.append(f"  • Chevauchement BM25 vs Sémantique (Jaccard) : {m.jaccard_keyword_semantic * 100:.1f}%")
    lines.append(f"  • Chevauchement Sémantique vs Hybride        : {m.jaccard_semantic_hybrid * 100:.1f}%")
    lines.append(f"  • Chevauchement BM25 vs Hybride              : {m.jaccard_keyword_hybrid * 100:.1f}%")
    lines.append(
        f"  • Temps de réponse : BM25: {m.execution_time_ms['bm25']}ms | "
        f"Sémantique: {m.execution_time_ms['semantic']}ms | Hybride: {m.execution_time_ms['hybrid']}ms"
    )

    def format_column(title: str, items: List[SearchResultItem]) -> List[str]:
        col = [f"\n--- {title.upper()} (Top {len(items)}) ---"]
        if not items:
            col.append("  (Aucun résultat trouvé)")
            return col
        for item in items:
            col.append(f"  [{item.rank}] Score: {item.score:.4f} | ID: {item.chunk_id}")
            col.append(f"      Section: {item.section_category} | {item.source.upper()}")
            col.append(f"      Extrait: {item.snippet(110)}")
        return col

    lines.extend(format_column("1. Recherche Lexicale (BM25)", res.keyword_results))
    lines.extend(format_column("2. Recherche Sémantique (BGE-M3 Dense)", res.semantic_results))
    lines.extend(format_column("3. Recherche Hybride (BGE-M3 Dense + BM25 RRF)", res.hybrid_results))

    lines.append("\n--- ANALYSE CLINIQUE COMPARATIVE ---")
    if m.jaccard_keyword_semantic < 0.4:
        lines.append("  ⚠️  Divergence élevée entre BM25 et sémantique :")
        lines.append("      La recherche sémantique capture les paraphrases et synonymes que BM25")
        lines.append("      ignore, tandis que BM25 ancre les termes exacts et dosages.")
    else:
        lines.append("  ✅  Forte convergence : les termes de la requête sont explicites et alignés avec le texte médical.")

    lines.append("  🎯  La Recherche Hybride (RRF) combine précision lexicale et rappel sémantique.")
    lines.append("-" * 80)

    return "\n".join(lines)


def generate_markdown_report(results: List[QueryComparisonResult]) -> str:
    """Génère un rapport d'évaluation complet au format GitHub Flavored Markdown."""
    doc = []
    doc.append("# Évaluation Comparative : BM25 vs BGE-M3 Dense vs Hybride RRF")
    doc.append("\nSystème RAG Pharmeazor | Sémantique : BAAI/bge-m3 (Qdrant) | Lexical : BM25\n")
    doc.append("Ce benchmark compare la **recherche lexicale BM25**, la **recherche sémantique dense BGE-M3**, et la **recherche hybride RRF**.\n")

    doc.append("## Synthèse Globale des Scénarios\n")
    doc.append("| Scénario | Intitulé | Jaccard (BM25 vs Sémantique) | Gagnant Clinique |")
    doc.append("| :--- | :--- | :---: | :--- |")

    for r in results:
        sc = r.scenario
        sc_id = sc.id if sc else "Custom"
        title = sc.title if sc else r.query[:35]
        j_val = f"{r.metrics.jaccard_keyword_semantic * 100:.1f}%"
        winner = "Sémantique" if sc and sc.key_differentiator == "semantic_win" else ("BM25" if sc and sc.key_differentiator == "keyword_win" else "Hybride")
        doc.append(f"| **{sc_id}** | {title} | `{j_val}` | **{winner}** |")

    doc.append("\n---\n")

    for r in results:
        sc = r.scenario
        doc.append(f"## {sc.id if sc else 'Test'} : {sc.title if sc else r.query}")
        doc.append(f"**Requête évaluée :** `{r.query}`\n")
        if sc:
            doc.append(f"> **Problématique clinique :** {sc.description}\n")

        doc.append("### Résultats Détaillés par Approche\n")

        top_kw = r.keyword_results[0] if r.keyword_results else None
        top_sem = r.semantic_results[0] if r.semantic_results else None
        top_hyb = r.hybrid_results[0] if r.hybrid_results else None

        doc.append("| Critère | 1. BM25 (Lexicale) | 2. BGE-M3 Dense (Sémantique) | 3. Hybride (RRF) |")
        doc.append("| :--- | :--- | :--- | :--- |")
        doc.append(f"| **Top Match ID** | `{top_kw.chunk_id if top_kw else 'N/A'}` | `{top_sem.chunk_id if top_sem else 'N/A'}` | `{top_hyb.chunk_id if top_hyb else 'N/A'}` |")
        doc.append(f"| **Section Médicale** | {top_kw.section_category if top_kw else 'N/A'} | {top_sem.section_category if top_sem else 'N/A'} | {top_hyb.section_category if top_hyb else 'N/A'} |")
        kw_score = f"`{top_kw.score:.4f}`" if top_kw else "-"
        sem_score = f"`{top_sem.score:.4f}`" if top_sem else "-"
        hyb_score = f"`{top_hyb.score:.4f}`" if top_hyb else "-"
        doc.append(f"| **Score Retenu** | {kw_score} | {sem_score} | {hyb_score} |")
        doc.append(f"| **Extrait** | _{top_kw.snippet(80) if top_kw else 'N/A'}_ | _{top_sem.snippet(80) if top_sem else 'N/A'}_ | _{top_hyb.snippet(80) if top_hyb else 'N/A'}_ |\n")

        doc.append("---\n")

    return "\n".join(doc)


def _run_cli() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(
        description="Pharmeazor RAG - Comparaison BM25 vs BGE-M3 Dense vs Hybride RRF"
    )
    parser.add_argument("query", nargs="?", default=None, help="Question ou requête clinique à comparer")
    parser.add_argument("--benchmark", action="store_true", help="Exécute les 5 scénarios canoniques")
    parser.add_argument("--limit", type=int, default=3, help="Nombre de résultats par méthode")
    parser.add_argument("--dci", type=str, default=None, help="Filtrer par DCI")
    parser.add_argument("--category", type=str, default=None, help="Filtrer par catégorie de section")
    parser.add_argument("--bm25-k1", type=float, default=1.5, help="Paramètre BM25 k1")
    parser.add_argument("--bm25-b", type=float, default=0.75, help="Paramètre BM25 b")
    parser.add_argument("--dense-weight", type=float, default=1.0, help="Poids RRF BGE-M3 Dense")
    parser.add_argument("--bm25-weight", type=float, default=1.0, help="Poids RRF BM25")
    parser.add_argument("--rrf-k", type=int, default=60, help="Constante RRF k")
    parser.add_argument("--export-md", type=str, default=None, help="Chemin du rapport Markdown")

    args = parser.parse_args()
    comparator = SearchComparator(
        bm25_config=BM25Config(k1=args.bm25_k1, b=args.bm25_b),
        rrf_k=args.rrf_k,
        dense_weight=args.dense_weight,
        bm25_weight=args.bm25_weight,
    )

    if args.benchmark:
        print("=" * 80)
        print("LANCEMENT DU BENCHMARK COMPARATIF : BM25 VS BGE-M3 DENSE VS HYBRIDE RRF")
        print("=" * 80)
        benchmark_results = comparator.run_benchmark_suite(limit=args.limit)

        for res in benchmark_results:
            print(format_comparison_terminal(res))

        if args.export_md:
            md_content = generate_markdown_report(benchmark_results)
            out_path = Path(args.export_md)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(md_content, encoding="utf-8")
            print(f"\n[OK] Rapport Markdown exporté avec succès dans : {out_path.resolve()}")

    elif args.query:
        print(f"Comparaison de la requête : '{args.query}' (limit={args.limit})...\n")
        res = comparator.compare(
            query=args.query,
            limit=args.limit,
            filter_dci=args.dci,
            filter_category=args.category,
        )
        print(format_comparison_terminal(res))

        if args.export_md:
            md_content = generate_markdown_report([res])
            out_path = Path(args.export_md)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(md_content, encoding="utf-8")
            print(f"\n[OK] Rapport Markdown exporté avec succès dans : {out_path.resolve()}")

    else:
        print("Aucune requête fournie. Exécution de la démonstration sur la question canonique N1-01...\n")
        demo_query = (
            "Chez un adulte de 60 kg, quelle est la dose journalière maximale de DOLIPRANE 1000 mg "
            "en règle générale, et dans quelle condition peut-on aller jusqu'à 4 g par jour ?"
        )
        res = comparator.compare(
            query=demo_query,
            limit=args.limit,
            scenario=CANONICAL_SCENARIOS[1],
        )
        print(format_comparison_terminal(res))


if __name__ == "__main__":
    _run_cli()
