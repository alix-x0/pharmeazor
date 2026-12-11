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

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

DECLARED_COLLECTION_DATE = "2026-11-10"
DECLARED_SOURCE = "project_team_declaration:data/sources.md#1"

#: Policy used by every response that exposes document versions.
#:
#: A *version* is the tuple ``(source, dossier, file_name, collection_date,
#: sha256(content)[:12])``. The corpus is never rewritten: the key is derived at
#: read time from the retrieval hit or from the KG relationship provenance.
VERSION_POLICY: Dict[str, Any] = {
    "key_fields": [
        "source",
        "dossier",
        "file_name",
        "collection_date",
        "content_sha256",
    ],
    "content_hash": "sha256(content)[:12]",
    "corpus_rewrite": False,
    "note": (
        "The version key is computed on read. Two documents with the same "
        "dossier/file_name but different collection_date or content hash are "
        "two distinct versions."
    ),
}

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
        "document_version_policy": dict(VERSION_POLICY),
        "thesaurus": dict(THESAURUS_PROVENANCE),
    }


# ---------------------------------------------------------------------------
# Document version keys
# ---------------------------------------------------------------------------

_VERSION_PRECISIONS = {"observed", "record_updated_at", "declared_date", "unknown"}


#: Original corpus root used to fingerprint a source document itself
#: (``data/outputs_data/01_paracetamol/1_1/001_DOLIPRANE.json``).
_DATA_ROOT = Path(__file__).resolve().parent.parent / "data" / "outputs_data"


def content_sha256(content: str) -> str:
    """Return the first 12 hex characters of ``sha256(content)``."""
    return hashlib.sha256(str(content or "").encode("utf-8")).hexdigest()[:12]


@lru_cache(maxsize=4096)
def _document_file_sha256(relative_path: str) -> Optional[str]:
    """Hash the source document file when it is available, else return None."""
    try:
        root = _DATA_ROOT.resolve()
        path = (root / relative_path).resolve()
        path.relative_to(root)
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except (OSError, ValueError):
        return None


def document_content_sha256(source_doc: Any, fallback_content: str) -> str:
    """Fingerprint the source document, falling back to the passage/evidence.

    Hashing the document file makes every fact or chunk of the same document
    share one version; the fallback keeps older indexes and tests (where the
    file is not available) deterministic.
    """
    relative_path = str(source_doc or "").replace("\\", "/").strip("/")
    if relative_path:
        digest = _document_file_sha256(relative_path)
        if digest:
            return digest
    return content_sha256(fallback_content)


def split_source_doc(source_doc: str) -> Tuple[str, str]:
    """Split a provenance path into ``(dossier, file_name)``.

    ``01_paracetamol/2_2/001_DOLIPRANE.json`` -> ``("01_paracetamol", "001_DOLIPRANE.json")``.
    When the path has a single component the dossier is empty.
    """
    normalized = str(source_doc or "").strip().replace("\\", "/").strip("/")
    if not normalized:
        return "", ""
    parts = [part for part in normalized.split("/") if part]
    if len(parts) <= 1:
        return "", (parts[0] if parts else "")
    return parts[0], parts[-1]


def infer_collection_date_precision(
    source: Any,
    collection_date: Any,
    precision: Any = None,
) -> str:
    """Label a date as observed, record-update or project-declared.

    An explicit precision always wins. Otherwise a declared project date is
    labelled ``declared_date`` and any other non-empty date is ``observed``
    (this is the best available label for KG relations ingested before the
    precision field existed).
    """
    if isinstance(precision, str) and precision in _VERSION_PRECISIONS:
        return precision

    date = str(collection_date).strip() if collection_date else ""
    if not date:
        return "unknown"
    if date == DECLARED_COLLECTION_DATE:
        return "declared_date"

    source_key = str(source or "").strip().lower().replace(" ", "_")
    for name, declared in COLLECTION_DATES.items():
        if declared == date and (name in source_key or source_key in name):
            return "declared_date"
    return "observed"


def build_version_key(
    source: Any,
    dossier: Any,
    file_name: Any,
    collection_date: Any,
    content: str,
    *,
    content_hash: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the five-component version key, without touching the corpus."""
    return {
        "source": str(source or "unknown").strip() or "unknown",
        "dossier": str(dossier or "").strip().strip("/"),
        "file_name": str(file_name or "").strip().strip("/"),
        "collection_date": str(collection_date).strip() if collection_date else None,
        "content_sha256": content_hash or content_sha256(content),
    }


def build_version_id(version_key: Dict[str, Any]) -> str:
    """Deterministic, readable ID derived from every version-key component."""
    source = version_key.get("source") or "unknown"
    dossier = version_key.get("dossier") or ""
    file_name = version_key.get("file_name") or "unknown"
    date = version_key.get("collection_date") or "unknown"
    digest = version_key.get("content_sha256") or content_sha256("")
    location = f"{dossier}/{file_name}" if dossier else file_name
    return f"v1:{source}:{location}@{date}#{digest}"


def build_document_version(
    *,
    source: Any,
    dossier: Any,
    file_name: Any,
    collection_date: Any,
    content: str,
    precision: Any = None,
    source_doc: Optional[str] = None,
) -> Dict[str, Any]:
    """Return the public version object for a retrieval hit or KG fact."""
    date = str(collection_date).strip() if collection_date else None
    if not source_doc:
        dossier_part = str(dossier or "").strip().strip("/")
        file_part = str(file_name or "").strip().strip("/")
        location = f"{dossier_part}/{file_part}" if dossier_part else file_part
        source_doc = location or None
    key = build_version_key(
        source,
        dossier,
        file_name,
        date,
        content,
        content_hash=document_content_sha256(source_doc, content),
    )
    return {
        "source_doc": source_doc,
        "collection_date": date,
        "precision": infer_collection_date_precision(source, date, precision),
        "version_id": build_version_id(key),
        "version_key": key,
    }


def annotate_document_version(content: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
    """Attach a version key to a hit's metadata in place and return it.

    Missing dates in a stale index are resolved through the same declared-date
    policy as the corpus, so the returned precision says ``declared_date``
    instead of pretending the date was observed.
    """
    md = metadata if isinstance(metadata, dict) else {}
    source = md.get("source") or md.get("source_authority") or "unknown"
    dossier = str(md.get("dossier") or "")
    file_name = str(md.get("file_name") or "")
    source_doc = str(md.get("source_doc") or md.get("source_path") or "")

    if (not dossier or not file_name) and source_doc:
        doc_dossier, doc_file = split_source_doc(source_doc)
        dossier = dossier or doc_dossier
        file_name = file_name or doc_file

    collection_date = md.get("collection_date")
    precision = md.get("collection_date_precision")
    if not collection_date:
        date_info = resolve_collection_date({"source": source, **md})
        collection_date = date_info["collection_date"]
        precision = precision or date_info["collection_date_precision"]

    version = build_document_version(
        source=source,
        dossier=dossier,
        file_name=file_name,
        collection_date=collection_date,
        content=content,
        precision=precision,
        source_doc=source_doc or None,
    )
    md.update(
        {
            "source_doc": version["source_doc"],
            "collection_date": version["collection_date"],
            "collection_date_precision": version["precision"],
            "version_id": version["version_id"],
            "version_key": version["version_key"],
        }
    )
    return version


def build_fact_version(
    *,
    source_doc: Any,
    collection_date: Any,
    content: str,
    source: Any = None,
    precision: Any = None,
    existing_version_id: Any = None,
) -> Dict[str, Any]:
    """Version object for one KG relation/fact provenance record.

    Relations ingested before the date policy may have no ``collection_date``.
    They inherit the same declared corpus date as the source documents, marked
    ``declared_date`` so it is never mistaken for an observed date.
    """
    date = collection_date
    if not date:
        date = DECLARED_COLLECTION_DATE
        precision = precision or "declared_date"
    dossier, file_name = split_source_doc(str(source_doc or ""))
    version = build_document_version(
        source=source or "unknown",
        dossier=dossier,
        file_name=file_name,
        collection_date=date,
        content=content,
        precision=precision,
        source_doc=str(source_doc) if source_doc else None,
    )
    if existing_version_id:
        version["version_id"] = str(existing_version_id)
    return version


def public_version(version: Dict[str, Any]) -> Dict[str, Any]:
    """Project a version down to the four fields exposed by the API."""
    return {
        "source_doc": version.get("source_doc"),
        "collection_date": version.get("collection_date"),
        "precision": version.get("precision", "unknown"),
        "version_id": version.get("version_id"),
    }


def unique_versions(versions: Any, *, include_empty: bool = False) -> list[Dict[str, Any]]:
    """Deduplicate version objects by ``version_id`` and keep a stable order."""
    unique: Dict[str, Dict[str, Any]] = {}
    for version in versions or []:
        if not isinstance(version, dict):
            continue
        version_id = version.get("version_id")
        if not version_id:
            continue
        projected = public_version(version)
        if not include_empty and not projected.get("source_doc"):
            continue
        unique.setdefault(str(version_id), projected)
    return sorted(
        unique.values(),
        key=lambda item: (
            str(item.get("source_doc") or ""),
            str(item.get("collection_date") or ""),
            str(item.get("version_id") or ""),
        ),
    )


__all__ = [
    "COLLECTION_DATES",
    "DECLARED_COLLECTION_DATE",
    "DECLARED_SOURCE",
    "THESAURUS_PROVENANCE",
    "VERSION_POLICY",
    "annotate_collection_date",
    "annotate_document_version",
    "build_document_version",
    "build_fact_version",
    "build_version_id",
    "build_version_key",
    "content_sha256",
    "document_content_sha256",
    "get_provenance_summary",
    "infer_collection_date_precision",
    "public_version",
    "resolve_collection_date",
    "split_source_doc",
    "unique_versions",
]
