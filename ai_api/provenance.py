"""Corpus collection-date provenance.

The source JSON files produced by the scrapers do **not** contain a
``collection_date`` (or ``date_collecte``) field. The project team nonetheless
declares a collection date of **2026-11-10** for every source in
``data/sources.md`` (section 1, "Collection Date").

This module turns that declaration into explicit metadata without rewriting the
3,359 original JSON files. Documents that already carry a real date always win;
otherwise the declared date is attached together with a provenance marker so a
reader can tell a declared date from an observed one.

Schema added to each document:

* ``collection_date``: ISO-8601 date (``YYYY-MM-DD``) or ``None``.
* ``collection_date_source``: where the date came from.
* ``collection_date_precision``: ``"observed"``, ``"record_updated_at"`` or
  ``"declared_date"``.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

DECLARED_COLLECTION_DATE = "2026-11-10"
DECLARED_SOURCE = "project_team_declaration:data/sources.md#1"

# Only sources actually present in data/outputs_data.
COLLECTION_DATES: Dict[str, str] = {
    "anpp": DECLARED_COLLECTION_DATE,
    "bdpm": DECLARED_COLLECTION_DATE,
    "dailymed": DECLARED_COLLECTION_DATE,
    "pharmnet": DECLARED_COLLECTION_DATE,
}


def resolve_collection_date(doc: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """Return the effective collection date plus its provenance for ``doc``.

    An existing ``collection_date`` / ``date_collecte`` / ``updated_at`` field is
    treated as observed. Otherwise the per-source declared date is used.
    """
    observed = doc.get("collection_date") or doc.get("date_collecte")
    if observed:
        return {
            "collection_date": str(observed),
            "collection_date_source": str(
                doc.get("collection_date_source") or "source_document"
            ),
            "collection_date_precision": "observed",
        }

    # ``updated_at`` is a record-update timestamp, not a collection date. Use it
    # only as a documented substitute, never labelled as an observed collection.
    updated_at = doc.get("updated_at")
    if updated_at:
        return {
            "collection_date": str(updated_at),
            "collection_date_source": str(
                doc.get("collection_date_source") or "updated_at"
            ),
            "collection_date_precision": "record_updated_at",
        }

    source = str(doc.get("source") or "").strip().lower()
    declared = COLLECTION_DATES.get(source)
    if declared:
        return {
            "collection_date": declared,
            "collection_date_source": DECLARED_SOURCE,
            "collection_date_precision": "declared_date",
        }

    return {
        "collection_date": None,
        "collection_date_source": "not_recorded",
        "collection_date_precision": "unknown",
    }


def annotate_collection_date(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Attach collection-date fields to ``doc`` in place and return it."""
    info = resolve_collection_date(doc)
    doc.setdefault("collection_date", info["collection_date"])
    doc.setdefault("collection_date_source", info["collection_date_source"])
    doc.setdefault("collection_date_precision", info["collection_date_precision"])
    return doc


#: Provenance of the ANSM interaction classification used by the KG.
#: No official Thésaurus file, version or URL exists in this repository; the
#: four severity levels are assigned by keyword rules over each RCP's §4.5.
THESAURUS_PROVENANCE: Dict[str, Any] = {
    "name": "ANSM Thésaurus des interactions médicamenteuses",
    "version": None,
    "version_status": "not_recorded",
    "ingested": False,
    "method": "keyword classification over RCP section 4.5",
    "note": (
        "The official ANSM Thésaurus dataset is not present in the repository. "
        "The four-level severity scale is applied by local extraction rules, "
        "not by matching against an official Thésaurus release."
    ),
}


def get_provenance_summary() -> Dict[str, Any]:
    """Return the corpus date policy and Thésaurus provenance in one mapping."""
    return {
        "collection_date_policy": {
            "declared_date": DECLARED_COLLECTION_DATE,
            "declared_source": DECLARED_SOURCE,
            "observed_fields_win": ["collection_date", "date_collecte", "updated_at"],
            "per_source": dict(COLLECTION_DATES),
        },
        "thesaurus": dict(THESAURUS_PROVENANCE),
    }


__all__ = [
    "COLLECTION_DATES",
    "DECLARED_COLLECTION_DATE",
    "DECLARED_SOURCE",
    "THESAURUS_PROVENANCE",
    "annotate_collection_date",
    "get_provenance_summary",
    "resolve_collection_date",
]
