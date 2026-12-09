"""
Tune the hybrid RRF fusion on the 37 ground-truth questions.

The script retrieves a large candidate pool once per retriever, then evaluates
fusion variants offline (k, weights, pool size, chunk vs. document aggregation)
so the comparison does not repeatedly re-encode queries.

Usage:
    python -m evaluation.scripts.tune_fusion
    python -m evaluation.scripts.tune_fusion --pool 50 --output evaluation/results/fusion_tuning.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.base import SearchHit, SearchQuery
from ai_api.Retrieval.vector_search.retriever import DrugRAGPipeline

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "evaluation" / "results" / "fusion_tuning.json"


def document_key(hit: SearchHit) -> str:
    md = hit.metadata or {}
    dossier = str(md.get("dossier") or "").strip()
    file_name = str(md.get("file_name") or "").strip()
    return f"{dossier}/{file_name}".strip("/") if file_name else hit.chunk_id


def hit_matches_sources(doc_refs: Sequence[str], expected_sources: Sequence[str]) -> bool:
    if not expected_sources or not doc_refs:
        return False
    for doc_ref in doc_refs:
        norm_ref = str(doc_ref).replace("\\", "/")
        parts = norm_ref.split("/")
        ref_file, ref_dossier = parts[-1], (parts[0] if len(parts) >= 2 else "")
        for src in expected_sources:
            src_parts = src.split("/")
            src_dossier = src_parts[0] if len(src_parts) >= 2 else ""
            src_file = src_parts[-1]
            if norm_ref == src:
                return True
            if ref_file == src_file and (
                not ref_dossier or not src_dossier or ref_dossier == src_dossier
            ):
                return True
    return False


def fuse(
    dense_hits: Sequence[SearchHit],
    bm25_hits: Sequence[SearchHit],
    *,
    k: int,
    dense_weight: float,
    bm25_weight: float,
    pool: int,
    aggregate_by: str,
) -> List[SearchHit]:
    fused: Dict[str, float] = {}
    best: Dict[str, SearchHit] = {}
    best_rank: Dict[str, int] = {}

    for hits, weight in ((dense_hits, dense_weight), (bm25_hits, bm25_weight)):
        seen: set[str] = set()
        for hit in list(hits)[:pool]:
            key = document_key(hit) if aggregate_by == "document" else hit.chunk_id
            if key in seen:
                continue
            seen.add(key)
            fused[key] = fused.get(key, 0.0) + weight * (1.0 / (k + hit.rank))
            if key not in best or hit.rank < best[key].rank:
                best[key] = hit
            if key not in best_rank or hit.rank < best_rank[key]:
                best_rank[key] = hit.rank

    ordered = sorted(fused, key=lambda key: (-fused[key], best_rank.get(key, 0), key))
    out: List[SearchHit] = []
    for rank, key in enumerate(ordered, start=1):
        original = best[key]
        out.append(
            SearchHit(
                chunk_id=original.chunk_id,
                score=fused[key],
                rank=rank,
                content=original.content,
                header=original.header,
                section_category=original.section_category,
                metadata=dict(original.metadata),
            )
        )
    return out


def source_refs(hits: Iterable[SearchHit]) -> List[str]:
    refs: List[str] = []
    for hit in hits:
        md = hit.metadata or {}
        refs.append(f"{md.get('dossier', '')}/{md.get('file_name', '')}".strip("/"))
    return refs


def evaluate(
    variants: Iterable[Tuple[int, float, float, int, str]],
    cached: Dict[str, Dict[str, List[SearchHit]]],
    gt_questions: Dict[str, List[str]],
    limit: int = 3,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for k, dw, bw, pool, aggregate_by in variants:
        hits = 0
        failures: List[str] = []
        for qid, expected in gt_questions.items():
            fused = fuse(
                cached[qid]["dense"],
                cached[qid]["bm25"],
                k=k,
                dense_weight=dw,
                bm25_weight=bw,
                pool=pool,
                aggregate_by=aggregate_by,
            )
            ok = hit_matches_sources(source_refs(fused[:limit]), expected)
            hits += int(ok)
            if not ok:
                failures.append(qid)
        rows.append(
            {
                "k": k,
                "dense_weight": dw,
                "bm25_weight": bw,
                "pool": pool,
                "aggregate_by": aggregate_by,
                "hits": hits,
                "total": len(gt_questions),
                "hit3": round(hits / len(gt_questions), 4) if gt_questions else 0.0,
                "failures": failures,
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Tune hybrid RRF fusion offline.")
    parser.add_argument("--pool", type=int, default=50, help="Candidate pool per retriever")
    parser.add_argument("--limit", type=int, default=3, help="Final rank cutoff (Hit@N)")
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions = dataset["questions"]
    gt_questions = {
        q["question_id"]: q.get("source_files") or []
        for q in questions
        if q.get("source_files")
    }

    print("Initializing DrugRAGPipeline (Qdrant + BM25 + BGE-M3)...")
    pipeline = DrugRAGPipeline()
    pipeline.ensure_bm25_indexed(auto_build=False)

    cached: Dict[str, Dict[str, List[SearchHit]]] = {}
    for idx, (qid, _) in enumerate(gt_questions.items(), start=1):
        q = next(x for x in questions if x["question_id"] == qid)
        query = SearchQuery(text=q["question"], limit=args.pool)
        cached[qid] = {
            "dense": pipeline.dense_retriever.search(query),
            "bm25": pipeline.bm25_retriever.search(query),
        }
        if idx % 10 == 0:
            print(f"Retrieved candidates for {idx}/{len(gt_questions)} questions...")

    variants = list(
        itertools.product(
            [5, 10, 20, 60],
            [1.0, 1.5, 2.0, 3.0],
            [1.0],
            [10, 20, 50],
            ["chunk", "document"],
        )
    )
    rows = evaluate(variants, cached, gt_questions, limit=args.limit)
    rows.sort(key=lambda row: (-row["hit3"], row["k"], row["pool"], row["aggregate_by"]))

    payload = {
        "pool_retrieved": args.pool,
        "limit": args.limit,
        "gt_questions": len(gt_questions),
        "variants": rows,
        "best": rows[0] if rows else None,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nWrote {output}")
    print("\nTop 10 variants:")
    for row in rows[:10]:
        print(
            f"  Hit@{args.limit}={row['hits']}/{row['total']} "
            f"k={row['k']} dense={row['dense_weight']} bm25={row['bm25_weight']} "
            f"pool={row['pool']} aggregate={row['aggregate_by']}"
        )


if __name__ == "__main__":
    main()
