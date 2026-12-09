"""
Reconcile the evaluation ground truth with the indexed corpus.

For every ``source_files`` entry in the 50-question dataset this script reports
whether the exact file exists, whether a sibling monograph of the same drug
exists under another strength/section, or whether nothing can be matched.

The output is a traceable manifest used by ``run_all_modes_eval.py`` to report
both:

* ``in_corpus_exact``: the original Excel reference exists byte-for-byte.
* ``in_corpus_resolved``: a sibling monograph can stand in for the reference.

Usage:
    python -m evaluation.scripts.reconcile_ground_truth
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
OUTPUT_PATH = PROJECT_ROOT / "evaluation" / "results" / "ground_truth_reconciliation.json"

_BRAND_PREFIX_RE = re.compile(r"^\d+[_\-\s]+")
_NON_WORD_RE = re.compile(r"[^a-z0-9]+")


def _brand_key(file_name: str) -> str:
    stem = Path(file_name).stem
    stem = _BRAND_PREFIX_RE.sub("", stem)
    # Keep hyphens inside brand names ("CO-IRBEZART"), only split on spaces or
    # underscores that separate the brand from its strength/form.
    first = re.split(r"[\s_]+", stem.strip())[0]
    return _NON_WORD_RE.sub("", first.casefold())


def _index_corpus(data_dir: Path) -> Dict[str, Path]:
    """Index the corpus by full relative path (dossier/subfolder/file.json).

    Keying by ``(dossier, file_name)`` silently collapses two files that share a
    name across strength subfolders (e.g. ``1_1/001_X.json`` and
    ``4_4/001_X.json``), which produced an off-by-one corpus count.
    """
    index: Dict[str, Path] = {}
    for path in data_dir.glob("*/*/*.json"):
        rel = path.relative_to(data_dir).as_posix()
        index[rel] = path
    return index


def _dossier_of(rel: str) -> str:
    return rel.split("/")[0] if "/" in rel else ""


def _resolve(
    expected: str,
    index: Dict[str, Path],
    brands_by_dossier: Dict[str, Dict[str, List[str]]],
    brands_global: Dict[str, List[str]],
) -> Dict[str, Any]:
    norm = expected.replace("\\", "/").strip()
    parts = norm.split("/")
    dossier = parts[0] if len(parts) >= 2 else ""
    file_name = parts[-1]

    if norm in index:
        return {
            "expected": expected,
            "status": "exact",
            "resolved": norm,
            "candidates": [norm],
        }

    candidates: List[str] = []
    status = "missing"

    # Same file name anywhere else (often a misclassified folder or strength).
    same_name = [rel for rel in index if rel.split("/")[-1] == file_name]
    if same_name:
        candidates = same_name
        if any(_dossier_of(rel) == dossier for rel in same_name):
            status = "sibling_same_dossier"
        else:
            status = "sibling_other_dossier"
    else:
        brand = _brand_key(file_name)
        same_dossier = brands_by_dossier.get(dossier, {}).get(brand, [])
        if same_dossier:
            status = "sibling_same_dossier"
            candidates = same_dossier
        else:
            global_matches = brands_global.get(brand, [])
            if global_matches:
                status = "sibling_global"
                candidates = global_matches

    candidates = sorted(dict.fromkeys(candidates))
    return {
        "expected": expected,
        "status": status,
        "resolved": candidates[0] if candidates else None,
        "candidates": candidates,
    }


def main() -> None:
    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    index = _index_corpus(DEFAULT_DATA_DIR)

    brands_by_dossier: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
    brands_global: Dict[str, List[str]] = defaultdict(list)
    for rel in index:
        dossier = _dossier_of(rel)
        brand = _brand_key(rel.split("/")[-1])
        if not brand:
            continue
        brands_by_dossier[dossier][brand].append(rel)
        brands_global[brand].append(rel)

    question_rows: List[Dict[str, Any]] = []
    status_counter: Counter[str] = Counter()
    exact_questions = 0
    resolved_questions = 0

    for question in dataset["questions"]:
        expected = list(question.get("source_files") or [])
        if not expected:
            continue

        resolved_entries = [_resolve(src, index, brands_by_dossier, brands_global) for src in expected]
        for entry in resolved_entries:
            status_counter[entry["status"]] += 1

        exact = all(entry["status"] == "exact" for entry in resolved_entries)
        resolved = all(entry["resolved"] for entry in resolved_entries)
        exact_questions += int(exact)
        resolved_questions += int(resolved)

        question_rows.append(
            {
                "question_id": question["question_id"],
                "bloc": question.get("bloc"),
                "expected_sources": expected,
                "resolved_sources": [entry["resolved"] for entry in resolved_entries],
                "in_corpus_exact": exact,
                "in_corpus_resolved": resolved,
                "entries": resolved_entries,
            }
        )

    payload = {
        "corpus_files": len(index),
        "gt_questions": len(question_rows),
        "questions_exact": exact_questions,
        "questions_resolved": resolved_questions,
        "source_status_counts": dict(status_counter),
        "questions": question_rows,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Wrote {OUTPUT_PATH}")
    print(f"Corpus files: {len(index)}")
    print(f"GT questions: {len(question_rows)}")
    print(f"Exact references: {exact_questions}/{len(question_rows)}")
    print(f"Resolved references: {resolved_questions}/{len(question_rows)}")
    print(f"Source status: {dict(status_counter)}")
    for row in question_rows:
        if not row["in_corpus_exact"]:
            print(f"  {row['question_id']}: {row['expected_sources']} -> {row['resolved_sources']}")


if __name__ == "__main__":
    main()
