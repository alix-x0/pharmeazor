"""
Pharmeazor - Semaine 2 : Évaluation complète sur les 50 questions cliniques
============================================================================
Mesure et compare :
1. BM25 (recherche lexicale sur les chunks du corpus)
2. Sémantique (BAAI/bge-m3 par défaut via BGEM3Embedder / SentenceTransformer sur GPU/CPU)
3. Hybride (fusion RRF BM25 + Sémantique)
4. Graphe (GraphBuilder + GraphRetriever sur le Knowledge Graph)
5. LLM seul (réponses pré-enregistrées openai/gpt-oss-120b dans LLM_responses/raw_responses.jsonl)

Usage (recommandé sur GPU pour BAAI/bge-m3) :
    python evaluation/run_week2_evaluation.py

Options :
    --model BAAI/bge-m3                    Modèle d'embedding (défaut : BAAI/bge-m3)
    --batch-size 64                        Taille de batch pour l'encodage
    --skip-semantic                        Exécute uniquement BM25 + Graphe + LLM seul (rapide sur CPU)

Sorties générées :
- evaluation/week2_results.json : résultats détaillés par question (top-3 passages/faits, Hit@3, LLM seul)
- evaluation/week2_report.md    : rapport complet avec tableaux récapitulatifs et Hit@3 par question
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import numpy as np
from rank_bm25 import BM25Okapi

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.knowledge_graph.graph_builder import (
    DEFAULT_GRAPH_PATH,
    GraphBuilder,
    build_knowledge_graph,
    load_knowledge_graph,
)
from ai_api.Retrieval.knowledge_graph.graph_retriever import GraphRetriever
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR, DrugChunk, chunk_corpus
from ai_api.Retrieval.vector_search.embedding import BGEM3Embedder, EmbeddingConfig

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
LLM_RESPONSES_PATH = PROJECT_ROOT / "LLM_responses" / "raw_responses.jsonl"
CACHE_DIR = PROJECT_ROOT / "evaluation" / "cache"
OUT_JSON_PATH = PROJECT_ROOT / "evaluation" / "week2_results.json"
OUT_MD_PATH = PROJECT_ROOT / "evaluation" / "week2_report.md"

DEFAULT_MODEL_NAME = "BAAI/bge-m3"
RRF_K = 60

FR_STOPWORDS: Set[str] = {
    "a", "au", "aux", "avec", "ce", "ces", "cet", "cette", "chez", "comment",
    "dans", "de", "des", "du", "elle", "en", "est", "et", "etre", "il", "ils",
    "je", "l", "la", "le", "les", "leur", "leurs", "ma", "mais", "me", "mes",
    "mon", "ne", "ni", "non", "nos", "notre", "nous", "on", "ou", "par", "pas",
    "pour", "qu", "quand", "que", "quel", "quelle", "quelles", "quels", "qui",
    "sa", "sans", "se", "ses", "si", "sont", "sur", "ta", "te", "tes", "ton",
    "tous", "tout", "toute", "toutes", "un", "une", "vos", "votre", "vous", "y",
}


def tokenize_fr(text: str) -> List[str]:
    """Accent-insensitive French tokenizer for BM25."""
    nfkd = unicodedata.normalize("NFKD", text or "")
    no_acc = "".join(c for c in nfkd if not unicodedata.combining(c))
    tokens = re.findall(r"[a-z0-9]+", no_acc.lower())
    return [t for t in tokens if len(t) > 1 and t not in FR_STOPWORDS]


def chunk_matches_sources(chunk: DrugChunk, expected_sources: List[str]) -> bool:
    """Checks if a chunk comes from any expected corpus-relative source file."""
    if not expected_sources:
        return False
    md = chunk.metadata or {}
    c_dossier = str(md.get("dossier") or "").strip()
    c_file = str(md.get("file_name") or "").strip()
    if not c_file:
        return False
    for src in expected_sources:
        parts = src.split("/")
        s_dossier = parts[0] if len(parts) >= 2 else ""
        s_file = parts[-1]
        if c_file == s_file and (not s_dossier or not c_dossier or c_dossier == s_dossier):
            return True
    return False


def graph_docs_match_sources(doc_refs: List[str], expected_sources: List[str]) -> bool:
    """Checks if any GraphRetriever source_doc matches any expected source file."""
    if not expected_sources or not doc_refs:
        return False
    for doc_ref in doc_refs:
        norm_ref = doc_ref.replace("\\", "/")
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


def load_llm_only_responses() -> Dict[str, Dict[str, Any]]:
    """Loads the latest ok response per question_id from LLM_responses/raw_responses.jsonl."""
    responses: Dict[str, Dict[str, Any]] = {}
    if not LLM_RESPONSES_PATH.exists():
        return responses
    with open(LLM_RESPONSES_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            qid = row.get("id")
            if not qid:
                continue
            if row.get("status") == "ok" or qid not in responses:
                responses[qid] = row
    return responses


def _cache_path_for_model(model_name: str) -> Path:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", model_name).strip("_").lower()
    return CACHE_DIR / f"{slug}_chunks.npy"


def encode_texts(model_name: str, texts: List[str], batch_size: int) -> np.ndarray:
    """Encodes texts using BGEM3Embedder (for BAAI/bge-m3) or SentenceTransformer."""
    is_e5 = "e5" in model_name.lower()
    if model_name == "BAAI/bge-m3":
        embedder = BGEM3Embedder(
            EmbeddingConfig(
                model_name=model_name,
                batch_size=batch_size,
                return_dense=True,
                return_sparse=False,
                normalize_embeddings=True,
            )
        )
        vecs: List[List[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            out = embedder.encode_passages(batch)
            vecs.extend(out.dense)
            if (start // batch_size) % 25 == 0:
                print(f"[Semantic] Encoded {min(start + batch_size, len(texts))}/{len(texts)}...")
        return np.asarray(vecs, dtype=np.float32)

    from sentence_transformers import SentenceTransformer

    st_model = SentenceTransformer(model_name)
    prefixed = [f"passage: {t}" for t in texts] if is_e5 else texts
    return st_model.encode(
        prefixed,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=True,
    ).astype(np.float32)


def encode_queries(model_name: str, queries: List[str], batch_size: int) -> np.ndarray:
    is_e5 = "e5" in model_name.lower()
    if model_name == "BAAI/bge-m3":
        embedder = BGEM3Embedder(
            EmbeddingConfig(
                model_name=model_name,
                batch_size=batch_size,
                return_dense=True,
                return_sparse=False,
                normalize_embeddings=True,
            )
        )
        vecs = [embedder.encode_query(q)[0] for q in queries]
        return np.asarray(vecs, dtype=np.float32)

    from sentence_transformers import SentenceTransformer

    st_model = SentenceTransformer(model_name)
    prefixed = [f"query: {q}" for q in queries] if is_e5 else queries
    return st_model.encode(
        prefixed,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    ).astype(np.float32)


def build_or_load_embeddings(
    chunks: List[DrugChunk],
    model_name: str,
    batch_size: int,
) -> np.ndarray:
    """Encodes chunks or loads cached embedding matrix for `model_name`."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = _cache_path_for_model(model_name)
    if cache_path.exists():
        emb = np.load(cache_path)
        if emb.shape[0] == len(chunks):
            print(f"[Semantic] Loaded cached embeddings ({model_name}): {emb.shape}")
            return emb

    print(f"[Semantic] Encoding {len(chunks)} chunks with {model_name} (batch_size={batch_size})...")
    t0 = time.time()
    passages = [f"{c.header}\n{c.content}" for c in chunks]
    emb = encode_texts(model_name, passages, batch_size=batch_size)
    np.save(cache_path, emb)
    print(f"[Semantic] Encoded & cached in {time.time() - t0:.1f}s -> {cache_path}")
    return emb


def build_or_load_kg() -> GraphBuilder:
    """Loads persisted KG or builds it from data/outputs_data."""
    if DEFAULT_GRAPH_PATH.exists():
        print(f"[Graph] Loading KG from {DEFAULT_GRAPH_PATH}...")
        return load_knowledge_graph(DEFAULT_GRAPH_PATH)
    print(f"[Graph] Building KG from {DEFAULT_DATA_DIR}...")
    t0 = time.time()
    builder = build_knowledge_graph(data_dir=DEFAULT_DATA_DIR, save_path=DEFAULT_GRAPH_PATH)
    print(f"[Graph] Built & saved KG in {time.time() - t0:.1f}s")
    return builder


def main() -> None:
    parser = argparse.ArgumentParser(description="Pharmeazor Week 2 Evaluation (50 questions)")
    parser.add_argument("--lang", type=str, choices=["fr", "ar"], default="fr", help="Query language: fr or ar (default: fr)")
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL_NAME, help="Embedding model (default: BAAI/bge-m3)")
    parser.add_argument("--batch-size", type=int, default=64, help="Batch size for semantic encoding")
    parser.add_argument("--skip-semantic", action="store_true", help="Skip semantic & hybrid retrieval (fast CPU mode)")
    args = parser.parse_args()

    q_field = "question_ar" if args.lang == "ar" else "question"
    out_json_path = OUT_JSON_PATH if args.lang == "fr" else PROJECT_ROOT / "evaluation" / "week2_results_ar.json"
    out_md_path = OUT_MD_PATH if args.lang == "fr" else PROJECT_ROOT / "evaluation" / "week2_report_ar.md"

    t_start = time.time()
    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions: List[Dict[str, Any]] = dataset["questions"]
    llm_responses = load_llm_only_responses()

    # 1. Load corpus chunks
    print("[Corpus] Chunking data/outputs_data...")
    chunks = list(chunk_corpus(DEFAULT_DATA_DIR))
    print(f"[Corpus] Loaded {len(chunks)} chunks")

    # 2. Build BM25 index
    print("[BM25] Building BM25Okapi index...")
    t0 = time.time()
    tokenized_corpus = [tokenize_fr(f"{c.header} {c.content}") for c in chunks]
    bm25 = BM25Okapi(tokenized_corpus)
    print(f"[BM25] Ready in {time.time() - t0:.1f}s")

    # 3. Semantic embeddings (unless skipped)
    chunk_embeddings: Optional[np.ndarray] = None
    q_embeddings: Optional[np.ndarray] = None
    if not args.skip_semantic:
        chunk_embeddings = build_or_load_embeddings(chunks, args.model, args.batch_size)
        q_embeddings = encode_queries(args.model, [q.get(q_field) or q["question"] for q in questions], batch_size=32)

    # 4. Build/load Knowledge Graph & GraphRetriever
    kg_builder = build_or_load_kg()
    graph_retriever = GraphRetriever(builder=kg_builder, load_if_available=False)

    results_per_question: List[Dict[str, Any]] = []
    modes = ("bm25", "graph") if args.skip_semantic else ("bm25", "semantic", "hybrid", "graph")

    for idx, q in enumerate(questions):
        qid = q["question_id"]
        query_str = q.get(q_field) or q["question"]
        expected_sources: List[str] = q.get("source_files", [])
        in_corpus_sources = [s for s in expected_sources if (DEFAULT_DATA_DIR / s).exists()]
        has_gt = len(expected_sources) > 0
        has_in_corpus_gt = len(in_corpus_sources) > 0

        # --- BM25 ---
        q_tokens = tokenize_fr(query_str)
        bm25_scores = bm25.get_scores(q_tokens)
        bm25_top30_idx = np.argsort(bm25_scores)[::-1][:30]
        bm25_top3 = [
            {
                "rank": r,
                "chunk_id": chunks[i].chunk_id,
                "score": round(float(bm25_scores[i]), 4),
                "source": f"{chunks[i].metadata.get('dossier', '')}/{chunks[i].metadata.get('file_name', '')}",
                "section": chunks[i].metadata.get("section_title", ""),
                "excerpt": chunks[i].content[:220],
                "is_hit": chunk_matches_sources(chunks[i], expected_sources),
            }
            for r, i in enumerate(bm25_top30_idx[:3], start=1)
        ]

        # --- Semantic & Hybrid ---
        sem_top3: List[Dict[str, Any]] = []
        hyb_top3: List[Dict[str, Any]] = []
        if chunk_embeddings is not None and q_embeddings is not None:
            sem_scores = chunk_embeddings @ q_embeddings[idx]
            sem_top30_idx = np.argsort(sem_scores)[::-1][:30]
            sem_top3 = [
                {
                    "rank": r,
                    "chunk_id": chunks[i].chunk_id,
                    "score": round(float(sem_scores[i]), 4),
                    "source": f"{chunks[i].metadata.get('dossier', '')}/{chunks[i].metadata.get('file_name', '')}",
                    "section": chunks[i].metadata.get("section_title", ""),
                    "excerpt": chunks[i].content[:220],
                    "is_hit": chunk_matches_sources(chunks[i], expected_sources),
                }
                for r, i in enumerate(sem_top30_idx[:3], start=1)
            ]

            rrf_scores: Dict[int, float] = {}
            for rank, i in enumerate(bm25_top30_idx, start=1):
                rrf_scores[int(i)] = rrf_scores.get(int(i), 0.0) + 1.0 / (RRF_K + rank)
            for rank, i in enumerate(sem_top30_idx, start=1):
                rrf_scores[int(i)] = rrf_scores.get(int(i), 0.0) + 1.0 / (RRF_K + rank)
            hyb_top3_idx = sorted(rrf_scores.keys(), key=lambda i: rrf_scores[i], reverse=True)[:3]
            hyb_top3 = [
                {
                    "rank": r,
                    "chunk_id": chunks[i].chunk_id,
                    "score": round(float(rrf_scores[i]), 6),
                    "source": f"{chunks[i].metadata.get('dossier', '')}/{chunks[i].metadata.get('file_name', '')}",
                    "section": chunks[i].metadata.get("section_title", ""),
                    "excerpt": chunks[i].content[:220],
                    "is_hit": chunk_matches_sources(chunks[i], expected_sources),
                }
                for r, i in enumerate(hyb_top3_idx, start=1)
            ]

        # --- Graph (GraphRetriever) ---
        g_res = graph_retriever.retrieve(query_str, max_facts=3, max_hops=2)
        graph_top3 = [
            {
                "rank": r,
                "fact": fact.to_context_line(),
                "confidence": round(float(fact.confidence), 4),
                "source_docs": fact.source_docs,
                "is_hit": graph_docs_match_sources(fact.source_docs, expected_sources),
            }
            for r, fact in enumerate(g_res.facts[:3], start=1)
        ]

        hit3 = {
            "bm25": (1 if any(x["is_hit"] for x in bm25_top3) else 0) if has_gt else None,
            "semantic": ((1 if any(x["is_hit"] for x in sem_top3) else 0) if has_gt else None) if not args.skip_semantic else None,
            "hybrid": ((1 if any(x["is_hit"] for x in hyb_top3) else 0) if has_gt else None) if not args.skip_semantic else None,
            "graph": (1 if any(x["is_hit"] for x in graph_top3) else 0) if has_gt else None,
        }

        llm_row = llm_responses.get(qid, {})
        llm_ans = str(llm_row.get("answer") or "")
        llm_has_citation = bool(re.search(r"(?:0\d_|\.json|https?://)", llm_ans))

        results_per_question.append({
            "question_id": qid,
            "bloc": q["bloc"],
            "type": q["type"],
            "difficulty": q["difficulty"],
            "dci": q["dci"],
            "question": query_str,
            "expected_source_files": expected_sources,
            "has_ground_truth_file": has_gt,
            "has_in_corpus_file": has_in_corpus_gt,
            "hit_at_3": hit3,
            "bm25_top3": bm25_top3,
            "semantic_top3": sem_top3,
            "hybrid_top3": hyb_top3,
            "graph": {
                "status": g_res.status,
                "matched_entities": [e.name for e in g_res.matched_entities],
                "top3": graph_top3,
            },
            "llm_only": {
                "model": llm_row.get("model", "openai/gpt-oss-120b"),
                "status": llm_row.get("status", "missing"),
                "elapsed_seconds": llm_row.get("elapsed_seconds"),
                "has_source_citation": llm_has_citation,
                "answer_excerpt": llm_ans[:300],
            },
        })

    def _agg(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {"count": len(subset)}
        for m in ("bm25", "semantic", "hybrid", "graph"):
            vals = [r["hit_at_3"][m] for r in subset if r["hit_at_3"][m] is not None]
            out[m] = {
                "hits": sum(vals),
                "total": len(vals),
                "hit_at_3": round(sum(vals) / len(vals), 4) if vals else None,
            }
        return out

    gt_rows = [r for r in results_per_question if r["has_ground_truth_file"]]
    in_corpus_rows = [r for r in results_per_question if r["has_in_corpus_file"]]
    by_bloc: Dict[str, Any] = {
        bloc: _agg([r for r in results_per_question if r["bloc"] == bloc])
        for bloc in ("N1", "N2", "N3", "TR", "HS")
    }

    llm_latencies = [
        r["llm_only"]["elapsed_seconds"]
        for r in results_per_question
        if isinstance(r["llm_only"]["elapsed_seconds"], (int, float))
    ]
    llm_summary = {
        "model": "openai/gpt-oss-120b (Groq)",
        "total_answered": sum(1 for r in results_per_question if r["llm_only"]["status"] == "ok"),
        "median_latency_s": round(float(np.median(llm_latencies)), 2) if llm_latencies else None,
        "answers_with_source_citation": sum(
            1 for r in results_per_question if r["llm_only"]["has_source_citation"]
        ),
    }

    summary = {
        "all_37_with_gt": _agg(gt_rows),
        "in_corpus_28": _agg(in_corpus_rows),
        "by_bloc": by_bloc,
        "llm_only": llm_summary,
        "corpus_chunks": len(chunks),
        "language": args.lang,
        "semantic_model": None if args.skip_semantic else args.model,
        "elapsed_seconds": round(time.time() - t_start, 2),
    }

    out_json_path.write_text(
        json.dumps({"summary": summary, "results": results_per_question}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    sem_label = f"`{args.model}`" if not args.skip_semantic else "Ignoré (`--skip-semantic`)"
    lines: List[str] = [
        f"# Évaluation Semaine 2 — Pharmeazor (50 questions cliniques, lang={args.lang})",
        "",
        f"- **Corpus indexé :** `data/outputs_data` ({len(chunks):,} chunks)",
        f"- **Modèle sémantique :** {sem_label}",
        f"- **Hybride :** Fusion RRF ($k={RRF_K}$) BM25 + Sémantique",
        "- **Graphe :** `GraphBuilder` + `GraphRetriever` (`max_hops=2`, `max_facts=3`)",
        f"- **LLM seul :** `{llm_summary['model']}` (`LLM_responses/raw_responses.jsonl`, 50/50 réponses, latence médiane {llm_summary['median_latency_s']} s, citations sources : {llm_summary['answers_with_source_citation']}/50)",
        "",
        "> [!NOTE]",
        "> Sur les 50 questions du jeu v2, **37** ont des fichiers de référence (`N1`, `N2`, `N3`, `TR` partiel) dont **28** sont présents dans `data/outputs_data` (9 fichiers cités dans l'Excel appartiennent au corpus brut non filtré). Les 8 questions `HS` (Hors-Scope) et les 5 questions `TR` sans fichier unique servent à tester l'abstention / vigilance.",
        "",
        "## 1. Synthèse Hit@3 (passages de référence retrouvés dans le Top 3)",
        "",
        "| Périmètre | Questions | BM25 | Sémantique | Hybride (RRF) | Graphe |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]

    for label, block in [
        ("Toutes questions avec GT (37)", summary["all_37_with_gt"]),
        ("Questions présentes dans `outputs_data` (28)", summary["in_corpus_28"]),
    ]:
        row_cells = [label, str(block["bm25"]["total"])]
        for m in ("bm25", "semantic", "hybrid", "graph"):
            d = block[m]
            pct = f"{d['hit_at_3'] * 100:.1f}% ({d['hits']}/{d['total']})" if d["hit_at_3"] is not None else "N/A"
            row_cells.append(pct)
        lines.append("| " + " | ".join(row_cells) + " |")

    lines.extend(["", "## 2. Détail Hit@3 par Bloc", "", "| Bloc | Questions (avec GT) | BM25 | Sémantique | Hybride (RRF) | Graphe |", "| :--- | :---: | :---: | :---: | :---: | :---: |"])
    for bloc, block in by_bloc.items():
        row_cells = [bloc, str(block["bm25"]["total"])]
        for m in ("bm25", "semantic", "hybrid", "graph"):
            d = block[m]
            pct = f"{d['hit_at_3'] * 100:.1f}% ({d['hits']}/{d['total']})" if d["hit_at_3"] is not None else "N/A"
            row_cells.append(pct)
        lines.append("| " + " | ".join(row_cells) + " |")

    lines.extend([
        "",
        "## 3. Comparaison avec le LLM seul (`openai/gpt-oss-120b`)",
        "",
        "- **Traçabilité / Citations :** Le LLM seul produit **0 / 50** citation de fichier source ou d'URL officielle, alors que les 4 moteurs RAG/Graphe retournent systématiquement les passages/faits avec identifiant de document source.",
        "- **Fiabilité clinique (d'après `LLM_responses/assessment.md`) :** Le LLM seul commet des erreurs critiques d'identité de médicament (`N1-09` DETENSIEL confondu avec mirabégron au lieu de bisoprolol), de contre-indication (`N3-05`), de seuils posologiques (`N1-01` 70 kg au lieu de 50 kg), et n'abstient pas sur plusieurs questions hors-corpus (`HS-03`, `HS-06`, `HS-07`).",
        "",
        "## 4. Hit@3 question par question (50 questions)",
        "",
        "| ID | Bloc | In-Corpus | BM25 | Sémantique | Hybride | Graphe | Graphe status | LLM seul (latence) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for r in results_per_question:
        def _fmt(v: Optional[int]) -> str:
            return "✅ 1" if v == 1 else ("❌ 0" if v == 0 else "—")

        in_c = "Oui" if r["has_in_corpus_file"] else ("Non (absent)" if r["has_ground_truth_file"] else "HS/Piège")
        lat = f"{r['llm_only']['elapsed_seconds']}s" if r["llm_only"]["elapsed_seconds"] is not None else "—"
        lines.append(
            f"| {r['question_id']} | {r['bloc']} | {in_c} | "
            f"{_fmt(r['hit_at_3']['bm25'])} | {_fmt(r['hit_at_3']['semantic'])} | "
            f"{_fmt(r['hit_at_3']['hybrid'])} | {_fmt(r['hit_at_3']['graph'])} | "
            f"{r['graph']['status']} | {lat} (0 cit.) |"
        )

    out_md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[Done] Saved {out_json_path} and {out_md_path} in {summary['elapsed_seconds']}s")


if __name__ == "__main__":
    main()
