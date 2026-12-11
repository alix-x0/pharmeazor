"""Generate an honest collection-date provenance manifest for the corpus.

The 3,359 source JSON files produced by the scrapers do not carry a
``collection_date`` field. Rather than silently rewriting them, this script
records:

* how many documents already carry an observed date;
* how many receive the project-team declared date (2026-11-10);
* how many remain unknown, by source.

It writes a machine-readable manifest next to the corpus and a copy under
``evaluation/results``. No source document is modified.

Usage:
    python -m evaluation.scripts.backfill_collection_dates
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.provenance import (  # noqa: E402
    DECLARED_COLLECTION_DATE,
    get_provenance_summary,
    resolve_collection_date,
)
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR  # noqa: E402

CORPUS_MANIFEST = DEFAULT_DATA_DIR / "_COLLECTION_DATES.json"
RESULTS_MANIFEST = PROJECT_ROOT / "evaluation" / "results" / "corpus_provenance.json"


def main() -> None:
    per_source: Dict[str, Counter] = defaultdict(Counter)
    resolutions: Counter = Counter()
    total = 0
    missing: list[str] = []

    for path in sorted(DEFAULT_DATA_DIR.glob("*/*/*.json")):
        if path.name.startswith("_"):
            continue
        total += 1
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - corrupt source file
            per_source["<unreadable>"]["error"] += 1
            missing.append(f"{path.relative_to(DEFAULT_DATA_DIR).as_posix()} ({exc})")
            continue

        source = str(doc.get("source") or "unknown").lower()
        info = resolve_collection_date(doc)
        precision = info["collection_date_precision"]
        resolutions[precision] += 1
        per_source[source][precision] += 1
        per_source[source]["total"] += 1
        if precision == "unknown":
            per_source[source]["unknown_date"] += 1

    payload: Dict[str, Any] = {
        "total_documents": total,
        "declared_collection_date": DECLARED_COLLECTION_DATE,
        "policy": "observed field wins; otherwise the project-team declared date is used",
        "resolution_counts": dict(resolutions),
        "per_source": {source: dict(counter) for source, counter in sorted(per_source.items())},
        "unreadable": missing,
        **get_provenance_summary(),
    }

    CORPUS_MANIFEST.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    RESULTS_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_MANIFEST.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Documents scanned: {total}")
    print(f"Resolution: {dict(resolutions)}")
    for source, counter in sorted(per_source.items()):
        print(f"  {source}: {dict(counter)}")
    print(f"Wrote {CORPUS_MANIFEST}")
    print(f"Wrote {RESULTS_MANIFEST}")


if __name__ == "__main__":
    main()
