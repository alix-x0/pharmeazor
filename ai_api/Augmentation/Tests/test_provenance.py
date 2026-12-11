"""Tests for corpus collection-date and Thésaurus provenance."""

from __future__ import annotations

import unittest

from ai_api.provenance import (
    DECLARED_COLLECTION_DATE,
    THESAURUS_PROVENANCE,
    annotate_collection_date,
    resolve_collection_date,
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


if __name__ == "__main__":
    unittest.main()
