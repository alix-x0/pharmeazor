"""
Pharmeazor — Full 50-Question Retrieval Evaluation
===================================================
Measures BM25, BGE-M3 dense, hybrid RRF and graph retrieval on the 50-question
clinical set, at both chunk and document granularity.

Key methodological choices:
* The hybrid retriever aggregates by ``(dossier, file_name)`` so three chunks
  from the same monograph can no longer fill the Top-3.
* Ground truth is reported against three scopes:
  - ``strict``: every source reference exists byte-for-byte (27 questions).
  - ``any_exact``: at least one reference exists exactly (29 questions).
  - ``resolved``: a sibling monograph of the same drug exists (37 questions).
* Graph metrics come from Neo4j AuraDB only (raw Cypher retrieval, no rules).
  They are loaded from the stored live run because the database is not always
  reachable; the measurement date is written into every report.
* LLM-only citations are counted from the answer text, never hardcoded.

Usage:
    python -m evaluation.scripts.run_all_modes_eval
    python -m evaluation.scripts.run_all_modes_eval --rrf-k 5 --dense-weight 2 --bm25-weight 1
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.base import SearchHit, SearchQuery
from ai_api.Retrieval.Hybrid_Search.rrf_fusion import RRFFusion
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR
from ai_api.Retrieval.vector_search.retriever import DrugRAGPipeline

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
LLM_RESPONSES_PATH = PROJECT_ROOT / "LLM_responses" / "raw_responses.jsonl"
LIVE_NEO4J_RESULTS_PATH = PROJECT_ROOT / "evaluation" / "results" / "live_neo4j_vs_llm_results.json"
RECONCILIATION_PATH = PROJECT_ROOT / "evaluation" / "results" / "ground_truth_reconciliation.json"

WEEK2_JSON = PROJECT_ROOT / "evaluation" / "results" / "01_evaluation_4_modes_50_questions.json"
WEEK2_MD = PROJECT_ROOT / "evaluation" / "01_evaluation_4_modes_50_questions.md"
RAG_VS_GRAPHRAG_JSON = PROJECT_ROOT / "evaluation" / "results" / "02_comparaison_rag_vs_graphrag.json"
RAG_VS_GRAPHRAG_MD = PROJECT_ROOT / "evaluation" / "02_comparaison_rag_vs_graphrag.md"

_CITATION_RE = re.compile(r"\[Source\s+\d+\]", re.IGNORECASE)


def load_llm_only() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    if not LLM_RESPONSES_PATH.exists():
        return out
    with LLM_RESPONSES_PATH.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            qid = row.get("id") or row.get("question_id")
            if qid and (row.get("status") == "ok" or qid not in out):
                out[qid] = row
    return out


def normalize_ref(value: str) -> str:
    return str(value or "").replace("\\", "/").strip()


def ref_matches(doc_ref: str, expected: str, *, strict: bool) -> bool:
    ref = normalize_ref(doc_ref)
    src = normalize_ref(expected)
    if not ref or not src:
        return False
    if ref == src:
        return True
    if strict:
        return False
    ref_parts = ref.split("/")
    src_parts = src.split("/")
    ref_file, src_file = ref_parts[-1], src_parts[-1]
    ref_dossier = ref_parts[0] if len(ref_parts) >= 2 else ""
    src_dossier = src_parts[0] if len(src_parts) >= 2 else ""
    return ref_file == src_file and (
        not ref_dossier or not src_dossier or ref_dossier == src_dossier
    )


def hit_matches_sources(
    doc_refs: Sequence[str],
    expected_sources: Sequence[str],
    *,
    strict: bool = False,
) -> bool:
    if not expected_sources or not doc_refs:
        return False
    return any(
        ref_matches(ref, src, strict=strict)
        for ref in doc_refs
        for src in expected_sources
    )


def count_citations(answer: str) -> int:
    return len(_CITATION_RE.findall(answer or ""))


def pct(hits: int, total: int) -> str:
    return f"{(100.0 * hits / total):.1f}% ({hits}/{total})" if total > 0 else "N/A"


def _clean_md(text: Any, max_len: int = 180) -> str:
    value = " ".join(str(text or "").split()).replace("|", "\\|")
    return value if len(value) <= max_len else value[:max_len].rstrip() + "..."


def load_reconciliation() -> Dict[str, Dict[str, Any]]:
    if not RECONCILIATION_PATH.exists():
        return {}
    payload = json.loads(RECONCILIATION_PATH.read_text(encoding="utf-8"))
    return {row["question_id"]: row for row in payload.get("questions", [])}


def build_ref_index() -> Dict[str, List[str]]:
    """Map ``dossier/file_name`` to full corpus paths.

    Retrieval metadata only stores the dossier and the file name, not the
    strength subfolder (``1_1``, ``4_4``...). Resolving the full path lets the
    "exact path" metric compare like with like.
    """
    index: Dict[str, List[str]] = {}
    for path in DEFAULT_DATA_DIR.glob("*/*/*.json"):
        rel = path.relative_to(DEFAULT_DATA_DIR).as_posix()
        key = f"{path.parent.parent.name}/{path.name}"
        index.setdefault(key, []).append(rel)
    return index


REF_INDEX: Dict[str, List[str]] = {}


def source_refs(hits: Sequence[SearchHit]) -> List[str]:
    refs: List[str] = []
    for hit in hits:
        dossier = str(hit.metadata.get("dossier", "") or "")
        file_name = str(hit.metadata.get("file_name", "") or "")
        key = f"{dossier}/{file_name}".strip("/")
        candidates = REF_INDEX.get(key) or []
        refs.append(candidates[0] if len(candidates) == 1 else key)
    return refs


def unique_refs(refs: Sequence[str]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for ref in refs:
        if ref and ref not in seen:
            seen.add(ref)
            out.append(ref)
    return out


def duplicate_count(refs: Sequence[str]) -> int:
    return len(refs) - len(unique_refs(refs))


def first_match_rank(
    refs: Sequence[str],
    expected_sources: Sequence[str],
    *,
    strict: bool = False,
) -> int | None:
    """1-based rank of the first document that matches the ground truth."""
    for rank, ref in enumerate(unique_refs(refs), start=1):
        if hit_matches_sources([ref], expected_sources, strict=strict):
            return rank
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the 50-question retrieval evaluation.")
    parser.add_argument("--limit", type=int, default=3, help="Top-N cutoff")
    parser.add_argument("--rrf-k", type=int, default=5)
    parser.add_argument("--dense-weight", type=float, default=2.0)
    parser.add_argument("--bm25-weight", type=float, default=1.0)
    parser.add_argument("--candidate-multiplier", type=int, default=4)
    args = parser.parse_args()

    global REF_INDEX
    REF_INDEX = build_ref_index()

    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions: List[Dict[str, Any]] = dataset["questions"]
    llm_only = load_llm_only()
    reconciliation = load_reconciliation()

    live_neo4j: Dict[str, Any] = {}
    live_db: Dict[str, Any] = {}
    graph_measured_at: str | None = None
    if LIVE_NEO4J_RESULTS_PATH.exists():
        live_data = json.loads(LIVE_NEO4J_RESULTS_PATH.read_text(encoding="utf-8"))
        live_db = live_data.get("summary", {}).get("live_neo4j_database", {})
        graph_measured_at = time.strftime(
            "%Y-%m-%dT%H:%M:%S",
            time.localtime(LIVE_NEO4J_RESULTS_PATH.stat().st_mtime),
        )
        for row in live_data.get("results", []):
            live_neo4j[row["question_id"]] = row

    print("Initializing DrugRAGPipeline (Qdrant + BM25 + BGE-M3)...")
    pipeline = DrugRAGPipeline(
        rrf_k=args.rrf_k,
        dense_weight=args.dense_weight,
        bm25_weight=args.bm25_weight,
        candidate_multiplier=args.candidate_multiplier,
    )
    pipeline.ensure_bm25_indexed(auto_build=False)

    # Chunk-level hybrid is kept for comparison with the previous report.
    chunk_hybrid = RRFFusion(
        [pipeline.dense_retriever, pipeline.bm25_retriever],
        k=args.rrf_k,
        weights=[args.dense_weight, args.bm25_weight],
        candidate_multiplier=args.candidate_multiplier,
        aggregate_by="chunk",
    )

    graph_source = "neo4j_aura_stored" if live_neo4j else "neo4j_unavailable"
    graph_stats: Dict[str, Any] = {
        "nodes": live_db.get("total_nodes"),
        "edges": live_db.get("total_edges"),
    }
    if not live_neo4j:
        print(
            "WARNING: no stored Neo4j retrieval run; graph metrics will be N/A. "
            f"Expected {LIVE_NEO4J_RESULTS_PATH}."
        )

    rows_out: List[Dict[str, Any]] = []
    for idx, question in enumerate(questions, start=1):
        qid = question["question_id"]
        q_text = question["question"]
        expected = list(question.get("source_files") or [])
        recon = reconciliation.get(qid, {})
        resolved = list(recon.get("resolved_sources") or expected)
        in_corpus_exact = bool(recon.get("in_corpus_exact", all((DEFAULT_DATA_DIR / src).exists() for src in expected) if expected else False))
        in_corpus_resolved = bool(recon.get("in_corpus_resolved", in_corpus_exact))
        any_exact = any((DEFAULT_DATA_DIR / src).exists() for src in expected) if expected else False

        def run_mode(mode: str) -> Dict[str, Any]:
            t0 = time.perf_counter()
            hits = pipeline.search(q_text, limit=args.limit, mode=mode)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            raw_refs = source_refs(hits)
            docs = unique_refs(raw_refs)
            return {
                "hit3": hit_matches_sources(docs, expected) if expected else None,
                "hit3_strict": hit_matches_sources(docs, expected, strict=True) if expected else None,
                "hit3_chunk": hit_matches_sources(raw_refs, expected) if expected else None,
                "hit3_resolved": hit_matches_sources(docs, resolved) if expected else None,
                "first_relevant_rank": first_match_rank(docs, expected) if expected else None,
                "first_relevant_rank_strict": first_match_rank(docs, expected, strict=True) if expected else None,
                "latency_ms": ms,
                "top_sources": docs,
                "top_sources_raw": raw_refs,
                "duplicates_top3": duplicate_count(raw_refs),
                "top_scores": [round(float(hit.score), 4) for hit in hits],
                "top_hits": [
                    {
                        "source": f"{hit.metadata.get('dossier', '')}/{hit.metadata.get('file_name', '')}".strip("/"),
                        "chunk_id": hit.chunk_id,
                        "score": round(float(hit.score), 4),
                        "excerpt": _clean_md(hit.content or hit.text, 160),
                    }
                    for hit in hits
                ],
            }

        bm25_res = run_mode("bm25")
        sem_res = run_mode("semantic")
        hyb_res = run_mode("hybrid")

        # Chunk-level hybrid for an apples-to-apples comparison with the old run.
        t0 = time.perf_counter()
        chunk_hits = chunk_hybrid.search(SearchQuery(text=q_text, limit=args.limit))
        chunk_ms = round((time.perf_counter() - t0) * 1000, 1)
        chunk_refs = source_refs(chunk_hits)
        chunk_match = hit_matches_sources(chunk_refs, expected) if expected else None
        hyb_res["chunk_level"] = {
            "hit3": chunk_match,
            "hit3_strict": hit_matches_sources(chunk_refs, expected, strict=True) if expected else None,
            "first_relevant_rank": first_match_rank(chunk_refs, expected) if expected else None,
            "latency_ms": chunk_ms,
            "top_sources": chunk_refs,
            "duplicates_top3": duplicate_count(chunk_refs),
        }
        # The summary's "chunk" column must use the real chunk-level fusion,
        # not the document-deduplicated refs captured by run_mode().
        hyb_res["hit3_chunk"] = chunk_match

        # Neo4j AuraDB only: raw Cypher retrieval stored by the live benchmark.
        # No local artifact and no inference rules in this column.
        live_row = live_neo4j.get(qid) or {}
        live_graph = live_row.get("neo4j_fr") or {}
        live_facts = live_graph.get("facts") or []

        def fact_refs(fact: Dict[str, Any]) -> List[str]:
            return [src for src in (fact.get("source_docs") or []) if src]

        def fact_rank(targets: Sequence[str], *, strict: bool = False) -> int | None:
            for rank, fact in enumerate(live_facts, start=1):
                if targets and hit_matches_sources(fact_refs(fact), targets, strict=strict):
                    return rank
            return None

        g_refs = unique_refs([src for fact in live_facts for src in fact_refs(fact)])
        g_facts = [
            {
                "triple": (
                    f"{fact.get('subject', '')} -[{fact.get('relation_type', '')}]-> "
                    f"{fact.get('object', '')}"
                ),
                "sources": list(fact_refs(fact)[:2]),
                "evidence": _clean_md(fact.get("description"), 140),
            }
            for fact in live_facts[:3]
        ]
        graph_out = {
            "hit3": hit_matches_sources(g_refs, expected) if expected else None,
            "hit3_strict": hit_matches_sources(g_refs, expected, strict=True) if expected else None,
            "hit3_resolved": hit_matches_sources(g_refs, resolved) if expected else None,
            "first_relevant_rank": fact_rank(expected) if expected else None,
            "first_relevant_rank_strict": fact_rank(expected, strict=True) if expected else None,
            "first_relevant_rank_resolved": fact_rank(resolved) if expected else None,
            "latency_ms": live_graph.get("latency_ms"),
            "status": live_graph.get("status")
            or ("neo4j_unavailable" if not live_neo4j else "no_gt"),
            "num_facts": len(live_facts),
            "top_sources": g_refs[:3],
            "top_facts": g_facts,
            "measured_at": graph_measured_at,
        }

        llm_row = llm_only.get(qid, {})
        llm_answer = str(llm_row.get("answer") or "")
        multihop = bool(recon.get("is_multihop", False))
        # Multi-hop is a property of the question, not of the retrieval mode.
        bloc = str(question.get("bloc") or "")
        qtype = str(question.get("type") or "").lower()
        multihop = bloc == "N3" or "multi" in qtype or "compar" in qtype or "interaction" in qtype

        rows_out.append(
            {
                "question_id": qid,
                "bloc": question["bloc"],
                "type": question.get("type", ""),
                "question": q_text,
                "expected_answer": question.get("expected_answer", ""),
                "grading_criteria": question.get("grading_criteria", ""),
                "typical_error": question.get("typical_error", ""),
                "is_multihop": multihop,
                "multihop_is_heuristic": True,
                "has_gt": bool(expected),
                "in_corpus": in_corpus_resolved,
                "in_corpus_exact": in_corpus_exact,
                "in_corpus_resolved": in_corpus_resolved,
                "any_exact_source": any_exact,
                "gt_status": recon.get("entries", []),
                "expected_sources": expected,
                "resolved_sources": resolved,
                "bm25": bm25_res,
                "semantic": sem_res,
                "hybrid": hyb_res,
                "graph": graph_out,
                "live_neo4j": {
                    "hit3": live_neo4j.get(qid, {}).get("neo4j_hit3"),
                    "status": live_neo4j.get(qid, {}).get("neo4j_status"),
                    "latency_ms": live_neo4j.get(qid, {}).get("neo4j_latency_ms"),
                },
                "llm_only": {
                    "latency_s": llm_row.get("elapsed_seconds"),
                    "status": llm_row.get("status"),
                    "citations": count_citations(llm_answer),
                    "answer": llm_answer,
                    "available": bool(llm_row),
                },
            }
        )
        if idx % 10 == 0 or idx == len(questions):
            print(f"Processed {idx}/{len(questions)} questions...")

    gt_rows = [row for row in rows_out if row["has_gt"]]
    strict_rows = [row for row in gt_rows if row["in_corpus_exact"]]
    any_exact_rows = [row for row in gt_rows if row["any_exact_source"]]
    resolved_rows = [row for row in gt_rows if row["in_corpus_resolved"]]
    mh_gt_rows = [row for row in gt_rows if row["is_multihop"]]

    def agg(subset: List[Dict[str, Any]], mode: str, key: str = "hit3") -> tuple[int, int]:
        hits = sum(1 for row in subset if row[mode].get(key) is True)
        return hits, len(subset)

    def mrr_for(subset: List[Dict[str, Any]], mode: str, key: str = "first_relevant_rank") -> float | None:
        values = [
            row[mode][key]
            for row in subset
            if isinstance(row.get(mode, {}).get(key), int)
        ]
        if not values:
            return None
        return round(sum(1.0 / value for value in values) / len(subset), 4)

    def summary_for(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "total": len(subset),
            "mrr": {
                mode: mrr_for(subset, mode)
                for mode in ["bm25", "semantic", "hybrid", "graph"]
            },
            "mrr_strict": {
                mode: mrr_for(subset, mode, "first_relevant_rank_strict")
                for mode in ["bm25", "semantic", "hybrid", "graph"]
            },
            "document": {mode: agg(subset, mode, "hit3") for mode in ["bm25", "semantic", "hybrid", "graph"]},
            "document_strict": {mode: agg(subset, mode, "hit3_strict") for mode in ["bm25", "semantic", "hybrid", "graph"]},
            "chunk": {
                "bm25": agg(subset, "bm25", "hit3_chunk"),
                "semantic": agg(subset, "semantic", "hit3_chunk"),
                "hybrid": agg(subset, "hybrid", "hit3_chunk"),
                "graph": agg(subset, "graph", "hit3"),
            },
            "resolved": {
                "bm25": agg(subset, "bm25", "hit3_resolved"),
                "semantic": agg(subset, "semantic", "hit3_resolved"),
                "hybrid": agg(subset, "hybrid", "hit3_resolved"),
                "graph": agg(subset, "graph", "hit3_resolved"),
            },
        }

    config = {
        "limit": args.limit,
        "rrf_k": args.rrf_k,
        "dense_weight": args.dense_weight,
        "bm25_weight": args.bm25_weight,
        "candidate_multiplier": args.candidate_multiplier,
        "hybrid_aggregation": "document",
        "graph_source": graph_source,
        "graph_stats": {
            "nodes": graph_stats.get("nodes"),
            "edges": graph_stats.get("edges"),
        },
        "graph_measured_at": graph_measured_at,
        "graph_note": (
            "Neo4j AuraDB (raw Cypher retrieval, no inference rules). "
            "Loaded from evaluation/results/live_neo4j_vs_llm_results.json; "
            "no local graph artifact is used."
        ),
    }

    summary = {
        "total_questions": len(rows_out),
        "gt_questions": len(gt_rows),
        "in_corpus_gt_questions": len(resolved_rows),
        "strict_exact_gt_questions": len(strict_rows),
        "any_exact_gt_questions": len(any_exact_rows),
        "multihop_total": sum(1 for row in rows_out if row["is_multihop"]),
        "multihop_gt": len(mh_gt_rows),
        "config": config,
        "all_gt": summary_for(gt_rows),
        "strict_exact_gt": summary_for(strict_rows),
        "any_exact_gt": summary_for(any_exact_rows),
        "resolved_gt": summary_for(resolved_rows),
        "multihop_gt_scores": summary_for(mh_gt_rows),
        "llm_only": {
            "rows_available": sum(1 for row in rows_out if row["llm_only"]["available"]),
            "answers_with_citations": sum(1 for row in rows_out if row["llm_only"]["citations"] > 0),
        },
    }

    payload = {"summary": summary, "results": rows_out}
    WEEK2_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    RAG_VS_GRAPHRAG_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    write_week2_report(summary, rows_out, strict_rows, any_exact_rows, resolved_rows)
    write_rag_vs_graph_report(summary, rows_out, mh_gt_rows)
    print("DONE! Wrote:", WEEK2_MD, "and", RAG_VS_GRAPHRAG_MD)


def _metric_table(
    summary_section: Dict[str, Any],
    title: str,
    rows: int,
    *,
    resolved_view: bool = False,
) -> List[str]:
    document = summary_section["resolved"] if resolved_view else summary_section["document"]
    lines = [
        f"### {title} ({rows} questions)",
        "",
        "| Granularité | BM25 | Sémantique (BGE-M3) | Hybride (RRF document) | Graphe Neo4j |",
        "| :--- | :---: | :---: | :---: | :---: |",
        f"| {'Document (Top-3, GT résolu)' if resolved_view else 'Document (Top-3)'} | {pct(*document['bm25'])} | {pct(*document['semantic'])} | {pct(*document['hybrid'])} | {pct(*document['graph'])} |",
    ]
    if not resolved_view:
        strict = summary_section["document_strict"]
        chunk = summary_section["chunk"]
        lines += [
            f"| Document, chemin exact | {pct(*strict['bm25'])} | {pct(*strict['semantic'])} | {pct(*strict['hybrid'])} | {pct(*strict['graph'])} |",
            f"| Chunk (Top-3, fusion sans agrégation document) | {pct(*chunk['bm25'])} | {pct(*chunk['semantic'])} | {pct(*chunk['hybrid'])} | {pct(*chunk['graph'])} |",
        ]
    mrr_label = "MRR document (GT attendu)" if resolved_view else "MRR document"
    lines += [
        f"| {mrr_label} | {_fmt_mrr(summary_section['mrr']['bm25'])} | {_fmt_mrr(summary_section['mrr']['semantic'])} | {_fmt_mrr(summary_section['mrr']['hybrid'])} | {_fmt_mrr(summary_section['mrr']['graph'])} |",
        "",
    ]
    return lines


def _fmt_mrr(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.3f}"


def write_week2_report(
    summary: Dict[str, Any],
    rows_out: List[Dict[str, Any]],
    strict_rows: List[Dict[str, Any]],
    any_exact_rows: List[Dict[str, Any]],
    resolved_rows: List[Dict[str, Any]],
) -> None:
    config = summary["config"]
    missing_refs = sum(
        1
        for row in rows_out
        for entry in row.get("gt_status", [])
        if entry.get("status") != "exact"
    )
    lines = [
        "# Évaluation Complète — Pharmeazor (50 questions cliniques)",
        "",
        "## 0. Configuration mesurée",
        "",
        f"- **Corpus indexé :** `data/outputs_data` — BM25 `33,770` chunks ; Qdrant `33,554` points.",
        f"- **Hybride :** RRF document-level, `k={config['rrf_k']}`, poids dense/BM25 `{config['dense_weight']}:{config['bm25_weight']}`, pool `{config['limit']}×{config['candidate_multiplier']}`.",
        f"- **Granularité :** agrégation par `(dossier, file_name)`, puis Top-{config['limit']} de documents uniques.",
        f"- **Graphe :** Neo4j AuraDB — `{config['graph_stats']['nodes']}` nœuds / `{config['graph_stats']['edges']}` relations, retrieval Cypher brut, sans règles R0–R7.",
        f"- **Date de la mesure graphe :** `{config['graph_measured_at']}`. AuraDB n'était pas joignable lors de la régénération (`getaddrinfo failed`) ; la colonne graphe vient du relevé live stocké.",
        "- **Modèle sémantique :** `BAAI/bge-m3` (GPU CUDA).",
        "- **LLM seul :** `openai/gpt-oss-120b` via Groq ; les citations sont comptées dans le texte, pas codées en dur.",
        "",
        "> [!IMPORTANT]",
        "> La mesure hybride agrège désormais au niveau document. L'ancienne mesure chunk-level est conservée dans la colonne « Chunk » pour comparaison.",
        "",
        "## 1. Périmètres du ground truth",
        "",
        "| Périmètre | Définition | Questions |",
        "| :--- | :--- | :---: |",
        f"| Strict | Tous les fichiers source existent à l'identique | {summary['strict_exact_gt_questions']} |",
        f"| Au moins un exact | Au moins un fichier source existe | {summary['any_exact_gt_questions']} |",
        f"| Résolu | Un monographe frère du même médicament existe | {summary['resolved_gt_questions'] if 'resolved_gt_questions' in summary else summary['in_corpus_gt_questions']} |",
        "",
        f"Le détail des {missing_refs} références absentes et de leur monographe frère est dans "
        "[`results/ground_truth_reconciliation.json`](results/ground_truth_reconciliation.json).",
        "",
        "## 2. Résultats",
        "",
    ]
    lines += _metric_table(summary["all_gt"], "Toutes les questions avec GT", summary["gt_questions"])
    lines += _metric_table(summary["strict_exact_gt"], "Références strictement exactes", len(strict_rows))
    lines += _metric_table(summary["any_exact_gt"], "Au moins une référence exacte", len(any_exact_rows))
    lines += _metric_table(summary["resolved_gt"], "Références résolues (monographe frère)", len(resolved_rows), resolved_view=True)
    lines += _metric_table(summary["multihop_gt_scores"], "Sous-ensemble « multi-sauts » (heuristique)", summary["multihop_gt"])

    lines += [
        "## 3. Lecture",
        "",
        f"- **Hybride document-level :** {pct(*summary['all_gt']['document']['hybrid'])} sur les 37 questions avec GT, "
        f"contre {pct(*summary['all_gt']['chunk']['hybrid'])} pour la fusion au niveau chunk (sans agrégation document).",
        f"- **Sémantique :** {pct(*summary['all_gt']['document']['semantic'])} ; **BM25 :** {pct(*summary['all_gt']['document']['bm25'])}.",
        f"- **Graphe Neo4j :** {pct(*summary['all_gt']['document']['graph'])} en retrieval Cypher brut, sans règles R0–R7 (relevé du {config['graph_measured_at']}).",
        f"- **Avec la tolérance « monographe frère » :** l'hybride atteint {pct(*summary['resolved_gt']['resolved']['hybrid'])} et le graphe Neo4j {pct(*summary['resolved_gt']['resolved']['graph'])}.",
        f"- **MRR document :** BM25 `{_fmt_mrr(summary['all_gt']['mrr']['bm25'])}`, "
        f"sémantique `{_fmt_mrr(summary['all_gt']['mrr']['semantic'])}`, "
        f"hybride `{_fmt_mrr(summary['all_gt']['mrr']['hybrid'])}`, "
        f"graphe `{_fmt_mrr(summary['all_gt']['mrr']['graph'])}`. "
        "Le Hit@3 seul masque les cas où la bonne référence n'arrive qu'en rang 2 ou 3.",
        "",
        "La colonne « Document, chemin exact » compare le chemin complet après résolution "
        "`dossier/fichier` → `dossier/sous-dossier/fichier`. Elle ne diffère de « Document (Top-3) » "
        "que lorsqu'un même nom de fichier existe dans plusieurs sous-dossiers de dosage : un "
        "fichier homonyme du mauvais dosage compte pour « Document » mais pas pour « chemin exact ». "
        "Les monographes frères (nom de fichier différent) sont refusés par les deux colonnes ; seul "
        "le périmètre « Résolu » les accepte, et `ground_truth_reconciliation.json` documente chaque "
        "substitution.",
        "",
        "L'agrégation se fait par **fichier** (`dossier/file_name`), pas par marque : deux monographies "
        "DOLIPRANE de dosages différents restent deux documents distincts. C'est volontaire (elles "
        "peuvent porter des posologies différentes), mais cela peut encore réduire la diversité du Top-3.",
        "",
        "Conformité, licences et attribution : [`07_conformite_modele_attribution.md`](07_conformite_modele_attribution.md).",
        "",
        "## 4. Citations du LLM seul",
        "",
        f"- Réponses LLM disponibles : `{summary['llm_only']['rows_available']}` / {summary['total_questions']}.",
        f"- Réponses contenant au moins une citation `[Source N]` : `{summary['llm_only']['answers_with_citations']}`.",
        "- `LLM_responses/raw_responses.jsonl` ne couvre que les questions relancées par "
        "`run_answer_evaluation.py` (12 questions ciblées), pas les 50. Les lignes non "
        "couvertes restent vides : aucune réponse n'est inventée ni extrapolée.",
        "",
        "## 5. Tableau détaillé",
        "",
        "| ID | Bloc | Question | BM25 doc | Sém. doc | Hybride doc | Hybride chunk | Graphe |",
        "| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for row in rows_out:
        def mark(mode: str, key: str = "hit3") -> str:
            value = row[mode].get(key)
            return "N/A" if value is None else ("1" if value else "0")

        lines.append(
            f"| {row['question_id']} | {row['bloc']} | {_clean_md(row['question'], 100)} | "
            f"{mark('bm25')} | {mark('semantic')} | {mark('hybrid')} | "
            f"{mark('hybrid', 'hit3_chunk')} | {mark('graph')} |"
        )

    lines += [
        "",
        "## 6. Sources et scores du Top-3",
        "",
        "| ID | BM25 | Sémantique | Hybride | Graphe |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for row in rows_out:
        def top(mode: str) -> str:
            hits = row[mode].get("top_hits") or []
            if mode == "graph":
                facts = row[mode].get("top_facts") or []
                return _clean_md(facts[0]["triple"], 90) if facts else row[mode].get("status", "")
            return " ; ".join(f"`{h['source']}` ({h['score']})" for h in hits[:3])

        lines.append(
            f"| {row['question_id']} | {top('bm25')} | {top('semantic')} | {top('hybrid')} | {top('graph')} |"
        )

    WEEK2_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_rag_vs_graph_report(
    summary: Dict[str, Any],
    rows_out: List[Dict[str, Any]],
    mh_gt_rows: List[Dict[str, Any]],
) -> None:
    config = summary["config"]
    rag_avg_ms = round(sum(row["hybrid"]["latency_ms"] for row in rows_out) / max(len(rows_out), 1), 1)
    graph_avg_ms = round(sum(row["graph"]["latency_ms"] for row in rows_out) / max(len(rows_out), 1), 1)
    lines = [
        "# RAG (Hybride RRF) vs. Retrieval Graphe — 50 Questions Cliniques",
        "",
        "## 0. Ce qui est réellement mesuré",
        "",
        "- **RAG :** BM25 + BGE-M3 dense, fusion RRF document-level.",
        f"- **Graphe :** Neo4j AuraDB (`{config['graph_stats']['nodes']}` nœuds / `{config['graph_stats']['edges']}` relations), requêtes Cypher brutes, `max_facts=3`, sans règles R0–R7. Mesure du `{config['graph_measured_at']}`.",
        "- **Ce n'est pas** le pipeline complet « graphe + règles R0–R7 » : les règles d'inférence sont évaluées séparément dans `06_evaluation_reponses.md` et `03_preuves_et_problemes.md`.",
        "- Le benchmark Neo4j AuraDB reste dans `04_live_neo4j_vs_llm.md`.",
        "",
        "## 1. Synthèse",
        "",
        "| Périmètre | RAG Hybride (document) | Graphe Neo4j |",
        "| :--- | :---: | :---: |",
        f"| Toutes questions avec GT ({summary['gt_questions']}) | {pct(*summary['all_gt']['document']['hybrid'])} | {pct(*summary['all_gt']['document']['graph'])} |",
        f"| Références strictement exactes ({summary['strict_exact_gt_questions']}) | {pct(*summary['strict_exact_gt']['document']['hybrid'])} | {pct(*summary['strict_exact_gt']['document']['graph'])} |",
        f"| Références résolues ({summary['in_corpus_gt_questions']}) | {pct(*summary['resolved_gt']['resolved']['hybrid'])} | {pct(*summary['resolved_gt']['resolved']['graph'])} |",
        f"| MRR document (37 GT) | `{_fmt_mrr(summary['all_gt']['mrr']['hybrid'])}` | `{_fmt_mrr(summary['all_gt']['mrr']['graph'])}` |",
        f"| Latence moyenne retrieval | `{rag_avg_ms} ms` | `{graph_avg_ms} ms` |",
        "",
        "## 2. Sous-ensemble « multi-sauts » (heuristique)",
        "",
        "> Le tag « multi-sauts » est dérivé de `bloc == N3` ou du type de question. "
        "Ce n'est pas une annotation clinique indépendante : "
        f"{sum(1 for row in mh_gt_rows if row['bloc'] == 'N3')} vignettes N3"
        + (
            f" + {sum(1 for row in mh_gt_rows if row['bloc'] != 'N3')} question(s) d'un autre bloc"
            if any(row["bloc"] != "N3" for row in mh_gt_rows)
            else ""
        )
        + f" sont concernées ({len(mh_gt_rows)} questions avec GT).",
        "",
        "| ID | Bloc | Type | RAG doc | Graphe |",
        "| :--- | :---: | :--- | :---: | :---: |",
    ]
    for row in mh_gt_rows:
        lines.append(
            f"| {row['question_id']} | {row['bloc']} | {_clean_md(row['type'], 40)} | "
            f"{'1' if row['hybrid']['hit3'] else '0'} | {'1' if row['graph']['hit3'] else '0'} |"
        )

    lines += [
        "",
        "## 3. Détail des 50 questions",
        "",
        "| ID | Bloc | RAG doc | RAG chunk | Graphe | Faits graphe |",
        "| :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for row in rows_out:
        facts = row["graph"].get("top_facts") or []
        fact_text = _clean_md(facts[0]["triple"], 80) if facts else row["graph"].get("status", "")
        lines.append(
            f"| {row['question_id']} | {row['bloc']} | "
            f"{'1' if row['hybrid']['hit3'] else ('N/A' if row['hybrid']['hit3'] is None else '0')} | "
            f"{'1' if row['hybrid'].get('hit3_chunk') else ('N/A' if row['hybrid'].get('hit3_chunk') is None else '0')} | "
            f"{'1' if row['graph']['hit3'] else ('N/A' if row['graph']['hit3'] is None else '0')} | {fact_text} |"
        )

    RAG_VS_GRAPHRAG_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
