"""Tests for corpus collection-date and Thésaurus provenance."""

from __future__ import annotations

import unittest
from pathlib import Path

from ai_api.provenance import (
    DECLARED_COLLECTION_DATE,
    THESAURUS_PROVENANCE,
    VERSION_POLICY,
    annotate_collection_date,
    annotate_document_version,
    build_document_version,
    content_sha256,
    resolve_collection_date,
    unique_versions,
)


class TestCollectionDateProvenance(unittest.TestCase):
    def test_curated_source_uses_declared_date(self):
        info = resolve_collection_date({"source": "anpp"})
        self.assertEqual(info["collection_date"], DECLARED_COLLECTION_DATE)
        self.assertEqual(info["collection_date_precision"], "declared_date")
        self.assertIn("sources.md", info["collection_date_source"])

    def test_real_collection_date_wins(self):
        info = resolve_collection_date(
            {"source": "bdpm", "collection_date": "2025-01-02"}
        )
        self.assertEqual(info["collection_date"], "2025-01-02")
        self.assertEqual(info["collection_date_precision"], "observed")

    def test_updated_at_is_not_labelled_as_collection(self):
        info = resolve_collection_date(
            {"source": "pharmnet", "updated_at": "2026-08-25T17:25:40"}
        )
        self.assertEqual(info["collection_date"], "2026-08-25T17:25:40")
        self.assertEqual(info["collection_date_precision"], "record_updated_at")

    def test_unknown_source_is_not_invented(self):
        info = resolve_collection_date({"source": "mystery"})
        self.assertIsNone(info["collection_date"])
        self.assertEqual(info["collection_date_precision"], "unknown")

    def test_annotate_does_not_overwrite_existing_value(self):
        doc = {"source": "anpp", "collection_date": "2024-04-04"}
        annotate_collection_date(doc)
        self.assertEqual(doc["collection_date"], "2024-04-04")
        self.assertEqual(doc["collection_date_precision"], "observed")

    def test_thesaurus_version_is_explicitly_absent(self):
        self.assertIsNone(THESAURUS_PROVENANCE["version"])
        self.assertEqual(THESAURUS_PROVENANCE["version_status"], "not_recorded")
        self.assertFalse(THESAURUS_PROVENANCE["ingested"])


class TestDocumentVersionKeys(unittest.TestCase):
    def test_version_key_has_five_components_without_corpus_rewrite(self):
        self.assertEqual(
            VERSION_POLICY["key_fields"],
            ["source", "dossier", "file_name", "collection_date", "content_sha256"],
        )
        self.assertFalse(VERSION_POLICY["corpus_rewrite"])
        self.assertEqual(
            content_sha256("Dose maximale 3000 mg"),
            content_sha256("Dose maximale 3000 mg"),
        )

    def test_two_collection_dates_produce_two_versions(self):
        first = build_document_version(
            source="anpp",
            dossier="01_paracetamol",
            file_name="001_DOLIPRANE.json",
            collection_date="2025-06-01",
            content="Dose maximale 3000 mg par jour.",
            precision="observed",
        )
        second = build_document_version(
            source="anpp",
            dossier="01_paracetamol",
            file_name="001_DOLIPRANE.json",
            collection_date="2026-11-10",
            content="Dose maximale 3000 mg par jour.",
            precision="declared_date",
        )

        self.assertNotEqual(first["version_id"], second["version_id"])
        versions = unique_versions([first, second, dict(first)])
        self.assertEqual(len(versions), 2)
        self.assertEqual(
            [version["collection_date"] for version in versions],
            ["2025-06-01", "2026-11-10"],
        )

    def test_changed_content_changes_the_version_id(self):
        old = build_document_version(
            source="anpp",
            dossier="01_paracetamol",
            file_name="001_DOLIPRANE.json",
            collection_date="2026-11-10",
            content="Dose maximale 3000 mg par jour.",
        )
        new = build_document_version(
            source="anpp",
            dossier="01_paracetamol",
            file_name="001_DOLIPRANE.json",
            collection_date="2026-11-10",
            content="Dose maximale 4000 mg par jour.",
        )

        self.assertNotEqual(
            old["version_key"]["content_sha256"],
            new["version_key"]["content_sha256"],
        )
        self.assertNotEqual(old["version_id"], new["version_id"])

    def test_two_facts_from_same_document_share_the_document_version(self):
        source_doc = "01_paracetamol/1_1/002_DOLIPRANE.json"
        if not (Path("data") / "outputs_data" / source_doc).exists():
            self.skipTest("corpus document not available")
        first = build_document_version(
            source="bdpm",
            dossier="01_paracetamol",
            file_name="002_DOLIPRANE.json",
            collection_date=DECLARED_COLLECTION_DATE,
            source_doc=source_doc,
            content="First evidence sentence from the document.",
        )
        second = build_document_version(
            source="bdpm",
            dossier="01_paracetamol",
            file_name="002_DOLIPRANE.json",
            collection_date=DECLARED_COLLECTION_DATE,
            source_doc=source_doc,
            content="Second, different evidence sentence from the same document.",
        )

        self.assertEqual(first["version_id"], second["version_id"])
        self.assertNotEqual(
            first["version_key"]["content_sha256"],
            content_sha256("First evidence sentence from the document."),
        )

    def test_annotate_document_version_adds_metadata_for_retrieval_hit(self):
        metadata = {
            "source": "anpp",
            "source_doc": "01_paracetamol/2_2/001_DOLIPRANE.json",
            "dossier": "01_paracetamol",
            "file_name": "001_DOLIPRANE.json",
            "collection_date": "2026-11-10",
            "collection_date_precision": "declared_date",
        }

        version = annotate_document_version("Dose maximale 3000 mg.", metadata)

        self.assertEqual(version["source_doc"], metadata["source_doc"])
        self.assertEqual(metadata["version_id"], version["version_id"])
        self.assertIn("2026-11-10", version["version_id"])
        self.assertEqual(metadata["version_key"]["content_sha256"], content_sha256("Dose maximale 3000 mg."))

    def test_qdrant_payload_without_source_path_still_gets_a_version(self):
        # Real embedded-Qdrant payloads carry dossier/file_name but may predate
        # source_path and a non-empty collection_date.
        metadata = {
            "source": "bdpm",
            "dossier": "34_bisoprolol",
            "file_name": "017_bisoprolol-eg-5-mg-comprime-secable.json",
            "collection_date": "",
        }

        version = annotate_document_version("Effet négatif sur la contractilité.", metadata)

        self.assertEqual(
            version["source_doc"],
            "34_bisoprolol/017_bisoprolol-eg-5-mg-comprime-secable.json",
        )
        self.assertEqual(version["collection_date"], DECLARED_COLLECTION_DATE)
        self.assertEqual(version["precision"], "declared_date")
        self.assertEqual(metadata["version_id"], version["version_id"])


if __name__ == "__main__":
    unittest.main()
