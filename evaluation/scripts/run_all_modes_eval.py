"""
Pharmeazor — Full 50-Question Evaluation (BM25, Semantic, Hybrid RRF, Graph, LLM-only)
& RAG vs. GraphRAG Comparison (with Multi-Hop Tagging)
======================================================================================
Uses the already-indexed Qdrant vector store (33,770 chunks) and persisted BM25 index
via `DrugRAGPipeline`, plus `GraphRetriever` / live Neo4j stats and pre-recorded
LLM-only responses (`LLM_responses/raw_responses.jsonl`).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.knowledge_graph.graph_builder import (
    DEFAULT_GRAPH_PATH,
    build_knowledge_graph,
    load_knowledge_graph,
)
from ai_api.Retrieval.knowledge_graph.graph_retriever import GraphRetriever
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR
from ai_api.Retrieval.vector_search.retriever import DrugRAGPipeline

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
LLM_RESPONSES_PATH = PROJECT_ROOT / "LLM_responses" / "raw_responses.jsonl"
LIVE_NEO4J_RESULTS_PATH = PROJECT_ROOT / "evaluation" / "results" / "live_neo4j_vs_llm_results.json"

WEEK2_JSON = PROJECT_ROOT / "evaluation" / "results" / "01_evaluation_4_modes_50_questions.json"
WEEK2_MD = PROJECT_ROOT / "evaluation" / "01_evaluation_4_modes_50_questions.md"
RAG_VS_GRAPHRAG_JSON = PROJECT_ROOT / "evaluation" / "results" / "02_comparaison_rag_vs_graphrag.json"
RAG_VS_GRAPHRAG_MD = PROJECT_ROOT / "evaluation" / "02_comparaison_rag_vs_graphrag.md"


def load_llm_only() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    if not LLM_RESPONSES_PATH.exists():
        return out
    with LLM_RESPONSES_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            qid = row.get("id")
            if qid and (row.get("status") == "ok" or qid not in out):
                out[qid] = row
    return out


def hit_matches_sources(doc_refs: List[str], expected_sources: List[str]) -> bool:
    if not expected_sources or not doc_refs:
        return False
    for doc_ref in doc_refs:
        norm_ref = str(doc_ref).replace("\\", "/")
        ref_parts = norm_ref.split("/")
        ref_file = ref_parts[-1]
        ref_dossier = ref_parts[0] if len(ref_parts) >= 2 else ""
        for src in expected_sources:
            src_parts = src.split("/")
            src_dossier = src_parts[0] if len(src_parts) >= 2 else ""
            src_file = src_parts[-1]
            if norm_ref == src:
                return True
            if ref_file == src_file and (not ref_dossier or not src_dossier or ref_dossier == src_dossier):
                return True
    return False


def is_multihop_question(q: Dict[str, Any]) -> bool:
    bloc = str(q.get("bloc") or "")
    qtype = str(q.get("type") or "").lower()
    return bloc == "N3" or "multi" in qtype or "compar" in qtype or "interaction" in qtype


def pct(hits: int, total: int) -> str:
    return f"{(100.0 * hits / total):.1f}% ({hits}/{total})" if total > 0 else "N/A"


def _clean_md(text: Any, max_len: int = 180) -> str:
    s = " ".join(str(text or "").split()).replace("|", "\\|")
    return s if len(s) <= max_len else s[:max_len].rstrip() + "..."


def main() -> None:
    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions: List[Dict[str, Any]] = dataset["questions"]
    llm_only = load_llm_only()

    live_neo4j: Dict[str, Any] = {}
    if LIVE_NEO4J_RESULTS_PATH.exists():
        live_data = json.loads(LIVE_NEO4J_RESULTS_PATH.read_text(encoding="utf-8"))
        for row in live_data.get("results", []):
            live_neo4j[row["question_id"]] = row

    print("Initializing DrugRAGPipeline (Qdrant + BM25 + BGE-M3)...")
    pipeline = DrugRAGPipeline()
    pipeline.ensure_bm25_indexed(auto_build=False)

    print("Loading Knowledge Graph...")
    kg = load_knowledge_graph(DEFAULT_GRAPH_PATH) if DEFAULT_GRAPH_PATH.exists() else build_knowledge_graph(DEFAULT_DATA_DIR)
    graph_retriever = GraphRetriever(kg)

    rows_out: List[Dict[str, Any]] = []
    for idx, q in enumerate(questions, start=1):
        qid = q["question_id"]
        q_text = q["question"]
        expected = q.get("source_files") or []
        in_corpus = any((DEFAULT_DATA_DIR / src).exists() for src in expected) if expected else False

        def run_rag_mode(mode: str) -> Dict[str, Any]:
            t0 = time.perf_counter()
            hits = pipeline.search(q_text, limit=3, mode=mode)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            refs = [
                f"{h.metadata.get('dossier', '')}/{h.metadata.get('file_name', '')}".strip("/")
                for h in hits
            ]
            top_hits = [
                {
                    "source": f"{h.metadata.get('dossier', '')}/{h.metadata.get('file_name', '')}".strip("/"),
                    "score": round(float(h.score), 4),
                    "excerpt": _clean_md(h.content or h.text, 160),
                }
                for h in hits
            ]
            return {
                "hit3": hit_matches_sources(refs, expected) if expected else None,
                "latency_ms": ms,
                "top_sources": refs,
                "top_scores": [round(float(h.score), 4) for h in hits],
                "top_hits": top_hits,
            }

        bm25_res = run_rag_mode("bm25")
        sem_res = run_rag_mode("semantic")
        hyb_res = run_rag_mode("hybrid")

        t0 = time.perf_counter()
        g_res = graph_retriever.retrieve(q_text, max_hops=2, max_facts=3)
        g_ms = round((time.perf_counter() - t0) * 1000, 1)
        g_refs = sorted({src for f in g_res.facts for src in f.source_docs if src})
        g_facts = [
            {
                "triple": f"{f.subject} -[{f.relation_type}]-> {f.object}",
                "sources": list(f.source_docs[:2]),
                "evidence": _clean_md((f.evidence_texts[0] if f.evidence_texts else f.description), 140),
            }
            for f in g_res.facts[:3]
        ]
        graph_out = {
            "hit3": hit_matches_sources(g_refs, expected) if expected else None,
            "latency_ms": g_ms,
            "status": g_res.status,
            "num_facts": len(g_res.facts),
            "top_sources": g_refs[:3],
            "top_facts": g_facts,
        }

        llm_row = llm_only.get(qid, {})
        multihop = is_multihop_question(q)

        rows_out.append({
            "question_id": qid,
            "bloc": q["bloc"],
            "type": q.get("type", ""),
            "question": q_text,
            "expected_answer": q.get("expected_answer", ""),
            "is_multihop": multihop,
            "has_gt": bool(expected),
            "in_corpus": in_corpus,
            "expected_sources": expected,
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
                "citations": 0,
                "answer": llm_row.get("answer", ""),
            },
        })
        if idx % 10 == 0 or idx == len(questions):
            print(f"Processed {idx}/{len(questions)} questions...")

    gt_rows = [r for r in rows_out if r["has_gt"]]
    corpus_rows = [r for r in rows_out if r["in_corpus"]]
    mh_gt_rows = [r for r in gt_rows if r["is_multihop"]]

    def agg(subset: List[Dict[str, Any]], mode: str) -> tuple[int, int]:
        hits = sum(1 for r in subset if r[mode]["hit3"] is True)
        return hits, len(subset)

    summary = {
        "total_questions": len(rows_out),
        "gt_questions": len(gt_rows),
        "in_corpus_gt_questions": len(corpus_rows),
        "multihop_total": sum(1 for r in rows_out if r["is_multihop"]),
        "multihop_gt": len(mh_gt_rows),
        "all_gt": {m: agg(gt_rows, m) for m in ["bm25", "semantic", "hybrid", "graph"]},
        "in_corpus_gt": {m: agg(corpus_rows, m) for m in ["bm25", "semantic", "hybrid", "graph"]},
        "multihop_gt_scores": {m: agg(mh_gt_rows, m) for m in ["bm25", "semantic", "hybrid", "graph"]},
    }

    WEEK2_JSON.write_text(json.dumps({"summary": summary, "results": rows_out}, ensure_ascii=False, indent=2), encoding="utf-8")
    RAG_VS_GRAPHRAG_JSON.write_text(json.dumps({"summary": summary, "results": rows_out}, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write Week 2 Report (4 modes + LLM seul)
    blocs = ["N1", "N2", "N3", "TR", "HS"]
    w2_lines = [
        "# Évaluation Complète — Pharmeazor (50 questions cliniques, 4 modes + LLM seul)",
        "",
        "- **Corpus indexé :** `data/outputs_data` (`33,770` chunks dans Qdrant + BM25 `bm25s`)",
        "- **Modèle sémantique :** `BAAI/bge-m3` (GPU CUDA)",
        "- **Hybride :** Fusion RRF ($k=60$) BM25 + Sémantique",
        "- **Graphe :** `GraphBuilder` + `GraphRetriever` (`max_hops=2`, `max_facts=3`) & Neo4j AuraDB (`15,287` nœuds, `111,145` relations)",
        "- **LLM seul :** `openai/gpt-oss-120b (Groq)` (`LLM_responses/raw_responses.jsonl`, 50/50 réponses, citations sources : `0/50`)",
        "",
        "> [!NOTE]",
        f"> Sur les 50 questions du jeu v2, **{len(gt_rows)}** ont des fichiers de référence (`expected_sources`) dont **{len(corpus_rows)}** sont présents dans `data/outputs_data`. Les questions `HS` (Hors-Scope) et `TR` sans fichier unique servent à tester l'abstention.",
        "",
        "## 1. Synthèse Hit@3 (4 modes)",
        "",
        "| Périmètre | Questions | BM25 | Sémantique (BGE-M3) | Hybride (RRF) | Graphe |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| Toutes questions avec GT ({len(gt_rows)}) | {len(gt_rows)} | {pct(*summary['all_gt']['bm25'])} | {pct(*summary['all_gt']['semantic'])} | {pct(*summary['all_gt']['hybrid'])} | {pct(*summary['all_gt']['graph'])} |",
        f"| Questions présentes dans `outputs_data` ({len(corpus_rows)}) | {len(corpus_rows)} | {pct(*summary['in_corpus_gt']['bm25'])} | {pct(*summary['in_corpus_gt']['semantic'])} | {pct(*summary['in_corpus_gt']['hybrid'])} | {pct(*summary['in_corpus_gt']['graph'])} |",
        "",
        "## 2. Détail Hit@3 par Bloc",
        "",
        "| Bloc | Questions (avec GT) | BM25 | Sémantique | Hybride (RRF) | Graphe |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for b in blocs:
        b_gt = [r for r in gt_rows if r["bloc"] == b]
        if not b_gt:
            w2_lines.append(f"| {b} | 0 | N/A | N/A | N/A | N/A |")
        else:
            w2_lines.append(
                f"| {b} | {len(b_gt)} | {pct(*agg(b_gt, 'bm25'))} | {pct(*agg(b_gt, 'semantic'))} | {pct(*agg(b_gt, 'hybrid'))} | {pct(*agg(b_gt, 'graph'))} |"
            )

    w2_lines += [
        "",
        "## 3. Comparaison avec le LLM seul (`openai/gpt-oss-120b`)",
        "",
        "- **Traçabilité / Citations :** Le LLM seul produit **0 / 50** citation de source officielle, tandis que BM25, Sémantique, Hybride et Graphe retournent systématiquement les identifiants de documents sources.",
        "- **Fiabilité clinique (`LLM_responses/assessment.md`) :** Le LLM seul commet des erreurs d'identité (`N1-09` DETENSIEL), de contre-indication (`N3-05`), de seuils posologiques (`N1-01`), et n'abstient pas sur plusieurs questions hors-scope (`HS-03`, `HS-06`, `HS-07`).",
        "",
        "## 4. Tableau détaillé question par question (50 questions — métriques, sources & valeurs)",
        "",
        "| ID | Bloc | Multi-hop | Question | Réponse attendue | Sources GT | BM25 (Hit@3 · ms · Top-1) | Sémantique (Hit@3 · ms · Top-1) | Hybride RRF (Hit@3 · ms · Top-1) | Graphe (Hit@3 · ms · Faits) | LLM seul (latence · citations · extrait) |",
        "| :--- | :---: | :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    def fmt_rag_cell(m_res: Dict[str, Any]) -> str:
        hit = "N/A" if m_res["hit3"] is None else ("1" if m_res["hit3"] else "0")
        hits = m_res.get("top_hits") or []
        top1 = f"`{hits[0]['source']}` ({hits[0]['score']})" if hits else "—"
        return f"Hit={hit} · {m_res['latency_ms']} ms · {top1}"

    def fmt_graph_cell(g_res: Dict[str, Any]) -> str:
        hit = "N/A" if g_res["hit3"] is None else ("1" if g_res["hit3"] else "0")
        facts = g_res.get("top_facts") or []
        f1 = _clean_md(facts[0]["triple"], 70) if facts else g_res["status"]
        return f"Hit={hit} · {g_res['latency_ms']} ms · {g_res['num_facts']} faits · {f1}"

    def fmt_passages(m_res: Dict[str, Any]) -> str:
        hits = m_res.get("top_hits") or []
        if not hits:
            return "—"
        return " ; ".join(f"[{i+1}] `{h['source']}` ({h['score']}): {h['excerpt']}" for i, h in enumerate(hits[:2]))

    def fmt_facts(g_res: Dict[str, Any]) -> str:
        facts = g_res.get("top_facts") or []
        if not facts:
            return f"({g_res['status']})"
        return " ; ".join(
            f"[{i+1}] {_clean_md(f['triple'], 80)} (`{', '.join(f['sources'])}`)"
            for i, f in enumerate(facts[:2])
        )

    for r in rows_out:
        mh = "Oui" if r["is_multihop"] else "Non"
        gt_src = ", ".join(f"`{s}`" for s in r["expected_sources"]) if r["expected_sources"] else "—"
        lat = f"{r['llm_only']['latency_s']}s" if r["llm_only"]["latency_s"] is not None else "—"
        llm_cell = f"{lat} · 0 cit. · {_clean_md(r['llm_only'].get('answer', ''), 120)}"
        w2_lines.append(
            f"| {r['question_id']} | {r['bloc']} | {mh} | {_clean_md(r['question'], 140)} | {_clean_md(r['expected_answer'], 140)} | {gt_src} | {fmt_rag_cell(r['bm25'])} | {fmt_rag_cell(r['semantic'])} | {fmt_rag_cell(r['hybrid'])} | {fmt_graph_cell(r['graph'])} | {llm_cell} |"
        )

    w2_lines += [
        "",
        "## 5. Passages et Faits récupérés par question (50 questions)",
        "",
        "| ID | Question | Passages BM25 (Top-2) | Passages Sémantique BGE-M3 (Top-2) | Passages Hybride RRF (Top-2) | Faits Graphe (Top-2) | Réponse LLM seul (extrait) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in rows_out:
        w2_lines.append(
            f"| {r['question_id']} | {_clean_md(r['question'], 110)} | {fmt_passages(r['bm25'])} | {fmt_passages(r['semantic'])} | {fmt_passages(r['hybrid'])} | {fmt_facts(r['graph'])} | {_clean_md(r['llm_only'].get('answer', ''), 140)} |"
        )

    WEEK2_MD.write_text("\n".join(w2_lines) + "\n", encoding="utf-8")

    # Write RAG vs GraphRAG Report
    rag_avg_ms = round(sum(r["hybrid"]["latency_ms"] for r in rows_out) / len(rows_out), 1)
    graph_avg_ms = round(sum(r["graph"]["latency_ms"] for r in rows_out) / len(rows_out), 1)
    rag_lines = [
        "# Comparaison RAG (Hybride RRF) vs. GraphRAG — 50 Questions Cliniques",
        "",
        f"- **Questions totales :** `50` (dont **{summary['multihop_total']}** questions multi-sauts identifiées, **{summary['multihop_gt']}** avec fichier de référence)",
        "- **RAG (Hybride RRF) :** `BM25 (bm25s) + BGE-M3 Dense (Qdrant 33,770 chunks)` fusionnés par RRF ($k=60$)",
        "- **GraphRAG :** `GraphBuilder / GraphRetriever` + Neo4j AuraDB (`15,287` nœuds, `111,145` relations) avec règles d'inférence (`R0`–`R6`) et vérification numérique",
        "",
        "## 1. Synthèse RAG vs. GraphRAG",
        "",
        "| Critère / Périmètre | RAG (Hybride RRF) | GraphRAG (Graphe) |",
        "| :--- | :---: | :---: |",
        f"| Hit@3 — Toutes questions avec GT ({len(gt_rows)}) | {pct(*summary['all_gt']['hybrid'])} | {pct(*summary['all_gt']['graph'])} |",
        f"| Hit@3 — Questions présentes dans `outputs_data` ({len(corpus_rows)}) | {pct(*summary['in_corpus_gt']['hybrid'])} | {pct(*summary['in_corpus_gt']['graph'])} |",
        f"| Hit@3 — Questions Multi-sauts (`≥ 5` requises, ici {len(mh_gt_rows)} avec GT) | {pct(*summary['multihop_gt_scores']['hybrid'])} | {pct(*summary['multihop_gt_scores']['graph'])} |",
        f"| Latence moyenne retrieval | `{rag_avg_ms} ms` | `{graph_avg_ms} ms` |",
        "| Explicabilité / Chemins multi-sauts | Passages textuels | Triplets + Chaînes `1..4` sauts + Règles `R0`–`R6` |",
        "",
        "## 2. Focus sur les Questions Multi-sauts (12 questions, valeurs détaillées)",
        "",
        "| ID | Bloc | Type | Question | Réponse attendue | RAG Hybride (Hit@3 · ms · Passages Top-2) | GraphRAG (Hit@3 · ms · Statut · Faits Top-2) |",
        "| :--- | :---: | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in rows_out:
        if not r["is_multihop"]:
            continue
        h_hit = "N/A" if r["hybrid"]["hit3"] is None else ("1" if r["hybrid"]["hit3"] else "0")
        g_hit = "N/A" if r["graph"]["hit3"] is None else ("1" if r["graph"]["hit3"] else "0")
        rag_lines.append(
            f"| {r['question_id']} | {r['bloc']} | {r['type']} | {_clean_md(r['question'], 120)} | {_clean_md(r['expected_answer'], 120)} | Hit={h_hit} · {r['hybrid']['latency_ms']} ms · {fmt_passages(r['hybrid'])} | Hit={g_hit} · {r['graph']['latency_ms']} ms · {r['graph']['status']} · {fmt_facts(r['graph'])} |"
        )

    rag_lines += [
        "",
        "## 3. Comparaison complète sur les 50 questions (RAG Hybride vs. GraphRAG)",
        "",
        "| ID | Bloc | Multi-hop | Question | Sources GT | RAG Hybride (Hit@3 · ms · Passages Top-2) | GraphRAG (Hit@3 · ms · Statut · Faits Top-2) |",
        "| :--- | :---: | :---: | :--- | :--- | :--- | :--- |",
    ]
    for r in rows_out:
        mh = "Oui" if r["is_multihop"] else "Non"
        gt_src = ", ".join(f"`{s}`" for s in r["expected_sources"]) if r["expected_sources"] else "—"
        h_hit = "N/A" if r["hybrid"]["hit3"] is None else ("1" if r["hybrid"]["hit3"] else "0")
        g_hit = "N/A" if r["graph"]["hit3"] is None else ("1" if r["graph"]["hit3"] else "0")
        rag_lines.append(
            f"| {r['question_id']} | {r['bloc']} | {mh} | {_clean_md(r['question'], 110)} | {gt_src} | Hit={h_hit} · {r['hybrid']['latency_ms']} ms · {fmt_passages(r['hybrid'])} | Hit={g_hit} · {r['graph']['latency_ms']} ms · {r['graph']['status']} · {fmt_facts(r['graph'])} |"
        )

    RAG_VS_GRAPHRAG_MD.write_text("\n".join(rag_lines) + "\n", encoding="utf-8")
    print("DONE! Wrote:", WEEK2_MD, "and", RAG_VS_GRAPHRAG_MD)


if __name__ == "__main__":
    main()
