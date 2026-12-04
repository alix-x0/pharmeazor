"""
Test Suite for Pharmeazor Knowledge Graph Relationship Extractor
================================================================
Tests entity and relationship extraction across clinical sections
using official monographs from data/outputs_data.

Run:
    python ai_api/Augmentation/knowledge_graph/test_relationship_extractor.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Retrieval.knowledge_graph.ontology import EntityType, RelationType
from ai_api.Retrieval.knowledge_graph.relationship_extractor import (
    DEFAULT_DATA_DIR,
    RelationshipExtractor,
)


class TestRelationshipExtractor(unittest.TestCase):

    def setUp(self):
        self.extractor = RelationshipExtractor()
        self.doliprane_path = DEFAULT_DATA_DIR / "01_paracetamol" / "1_1" / "001_DOLIPRANE.json"

    def test_doliprane_extraction(self):
        """Verify full entity and relationship extraction on official Doliprane RCP."""
        if not self.doliprane_path.exists():
            self.skipTest(f"File not found: {self.doliprane_path}")

        result = self.extractor.extract_from_file(self.doliprane_path)

        self.assertGreater(len(result.entities), 20, "Should extract numerous clinical entities")
        self.assertGreater(len(result.relations), 20, "Should extract numerous clinical relations")

        rel_types = {r.relation_type for r in result.relations}

        # Check essential clinical relation types
        self.assertIn(RelationType.CONTAINS_ACTIVE_INGREDIENT, rel_types)
        self.assertIn(RelationType.MANUFACTURED_BY, rel_types)
        self.assertIn(RelationType.TREATS, rel_types)
        self.assertIn(RelationType.CONTRAINDICATED_FOR, rel_types)
        self.assertIn(RelationType.INTERACTS_WITH, rel_types)
        self.assertIn(RelationType.HAS_ADVERSE_EFFECT, rel_types)
        self.assertIn(RelationType.REQUIRES_PRECAUTION_FOR, rel_types)

        # Verify CONTRAINDICATION entities were extracted from section 4.3
        contra_entities = [e for e in result.entities if e.entity_type == EntityType.CONTRAINDICATION]
        self.assertGreater(len(contra_entities), 0, "Should extract CONTRAINDICATION entities from 4.3")

        # Check specific triples
        active_ing_rel = next(
            r for r in result.relations if r.relation_type == RelationType.CONTAINS_ACTIVE_INGREDIENT
        )
        self.assertEqual(active_ing_rel.source_id, "drug_doliprane")
        self.assertEqual(active_ing_rel.target_id, "active_ingredient_paracetamol")

        lab_rel = next(
            r for r in result.relations if r.relation_type == RelationType.MANUFACTURED_BY
        )
        self.assertEqual(lab_rel.source_id, "drug_doliprane")
        self.assertEqual(lab_rel.target_id, "laboratory_propharmal_spa")

        # Check interactions extracted
        interactions = [
            r for r in result.relations if r.relation_type == RelationType.INTERACTS_WITH
        ]
        self.assertGreater(len(interactions), 0)
        target_ids = {r.target_id for r in interactions}
        self.assertTrue(
            any("antivitamine" in tid for tid in target_ids),
            "Should extract interaction with Antivitamines K",
        )

    def test_corpus_streaming(self):
        """Test streaming extraction from first 2 monographs."""
        result = self.extractor.extract_from_corpus(
            data_dir=DEFAULT_DATA_DIR,
            dossiers=["01_paracetamol"],
            max_docs=2,
        )
        self.assertGreater(len(result.relations), 0)
        self.assertGreater(len(result.entities), 0)

    def test_bdpm_and_dailymed_dci_fallback(self):
        """Verify BDPM and DailyMed docs with empty dci resolve to ACTIVE_INGREDIENT."""
        bdpm_path = DEFAULT_DATA_DIR / "01_paracetamol" / "4_4" / "011_paracetamol-teva-500-mg-gelule.json"
        dailymed_path = DEFAULT_DATA_DIR / "01_paracetamol" / "3_3" / "002_ac-fast-paracetamol-capsule-coated.json"

        for path in (bdpm_path, dailymed_path):
            if not path.exists():
                self.skipTest(f"File not found: {path}")
            res = self.extractor.extract_from_file(path)
            dci_rels = [
                r for r in res.relations if r.relation_type == RelationType.CONTAINS_ACTIVE_INGREDIENT
            ]
            self.assertEqual(len(dci_rels), 1, f"Expected CONTAINS_ACTIVE_INGREDIENT for {path.name}")
            self.assertEqual(dci_rels[0].target_id, "active_ingredient_paracetamol")


if __name__ == "__main__":
    unittest.main(verbosity=2)
