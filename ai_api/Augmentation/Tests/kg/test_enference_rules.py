"""
    how to run ? : 
        pytest ai_api/Augmentation/tests/ -v
"""
import unittest

from ai_api.Augmentation.inference_rules import (
    _auth_val,
    rows_to_facts,
    dedupe_keep_best,
    detect_conflicts,
    apply_rules,
    format_conflict_notice,
)
from ai_api.provenance import DECLARED_COLLECTION_DATE, content_sha256


ROW_OK = {
    "start_name": "DOLIPRANE", "start_type": "DRUG",
    "r1_type": "CONTAINS_ACTIVE_INGREDIENT",
    "r1_props": {"source_doc": "RCP ANPP", "source_authority": "ANPP_RCP"},
    "mid_name": "PARACÉTAMOL", "mid_type": "ACTIVE_INGREDIENT",
    "r2_type": "HAS_MAX_DOSE",
    "r2_props": {"source_doc": "RCP ANPP", "source_authority": "ANPP_RCP"},
    "end_name": "4 g/jour", "end_type": "DOSAGE_RULE",
}

ENTITY_OK = [{"id": "doliprane", "name": "DOLIPRANE", "entity_type": "DRUG"}]




class TestAuthVal(unittest.TestCase):

    def test_known_authority_returns_rank(self):

        self.assertEqual(_auth_val("ANPP_RCP"), 1)
        self.assertEqual(_auth_val("NON_OFFICIEL"), 5)

    def test_integer_passed_through(self):
        self.assertEqual(_auth_val(3), 3)

    def test_none_returns_worst(self):
        self.assertEqual(_auth_val(None), 99)

    def test_unknown_string_returns_worst(self):
        self.assertEqual(_auth_val("INCONNU"), 99)




class TestRowsToFacts(unittest.TestCase):

    def test_single_row_becomes_two_facts(self):
        facts = rows_to_facts([ROW_OK])
        self.assertEqual(len(facts), 2)

    def test_fact_provenance_contains_version_key(self):
        row = {
            "start_name": "DOLIPRANE", "start_type": "DRUG",
            "r1_type": "CONTAINS_ACTIVE_INGREDIENT",
            "r1_props": {
                "source_doc": "01_paracetamol/2_2/001_DOLIPRANE.json",
                "source_authority": "ANPP_RCP",
                "collection_date": "2026-11-10",
                "description": "Doliprane contient du paracétamol.",
            },
            "mid_name": "PARACÉTAMOL", "mid_type": "ACTIVE_INGREDIENT",
            "r2_type": None, "end_name": None,
        }

        fact = rows_to_facts([row])[0]

        self.assertEqual(fact["collection_date"], "2026-11-10")
        self.assertIn("2026-11-10", fact["version_id"])
        self.assertEqual(
            fact["version_key"]["content_sha256"],
            content_sha256("Doliprane contient du paracétamol."),
        )

    def test_fact_without_collection_date_uses_declared_date(self):
        row = {
            "start_name": "DOLIPRANE", "start_type": "DRUG",
            "r1_type": "CONTAINS_ACTIVE_INGREDIENT",
            "r1_props": {
                "source_doc": "01_paracetamol/1_1/002_DOLIPRANE.json",
                "source_authority": "ANPP_RCP",
                "description": "Doliprane contient du paracétamol.",
            },
            "mid_name": "PARACÉTAMOL", "mid_type": "ACTIVE_INGREDIENT",
            "r2_type": None, "end_name": None,
        }

        fact = rows_to_facts([row])[0]

        self.assertEqual(fact["collection_date"], DECLARED_COLLECTION_DATE)
        self.assertEqual(fact["collection_date_precision"], "declared_date")
        self.assertIn(DECLARED_COLLECTION_DATE, fact["version_id"])

    def test_hop1_extracted(self):
        facts = rows_to_facts([ROW_OK])
        hop1 = [f for f in facts if f["hop"] == 1][0]
        self.assertEqual(hop1["subject"], "DOLIPRANE")
        self.assertEqual(hop1["relation"], "CONTAINS_ACTIVE_INGREDIENT")
        self.assertEqual(hop1["object"], "PARACÉTAMOL")

    def test_hop2_extracted(self):
        facts = rows_to_facts([ROW_OK])
        hop2 = [f for f in facts if f["hop"] == 2][0]
        self.assertEqual(hop2["subject"], "PARACÉTAMOL")
        self.assertEqual(hop2["relation"], "HAS_MAX_DOSE")
        self.assertEqual(hop2["object"], "4 g/jour")

    def test_source_authority_preserved(self):
        facts = rows_to_facts([ROW_OK])
        for f in facts:
            self.assertEqual(f["source_authority"], "ANPP_RCP")

    def test_row_without_hop2_yields_one_fact(self):
        row_no_hop2 = {
            "start_name": "A", "start_type": "DRUG",
            "r1_type": "TREATS", "r1_props": {},
            "mid_name": "B", "mid_type": "INDICATION",
            "r2_type": None, "end_name": None,
        }
        facts = rows_to_facts([row_no_hop2])
        self.assertEqual(len(facts), 1)

    def test_invalid_confidence_does_not_crash(self):
        row = dict(ROW_OK)
        row["r1_props"] = {"confidence": "not-a-number"}
        row["r2_props"] = None
        facts = rows_to_facts([row])
        hop1 = facts[0]
        self.assertEqual(hop1["confidence"], 1.0)

    def test_non_dict_properties_are_treated_as_empty(self):
        row = dict(ROW_OK)
        row["r1_props"] = "invalid"
        row["r2_props"] = ["invalid"]
        facts = rows_to_facts([row])
        # Both hops are emitted from the row; invalid props only empty the
        # provenance fields, they do not suppress the relationship itself.
        self.assertEqual(len(facts), 2)
        self.assertIsNone(facts[0]["source_doc"])
        self.assertIsNone(facts[1]["source_doc"])


class TestDedupeKeepBest(unittest.TestCase):

    def _fact(self, source_authority, source_doc="x"):
        return {
            "subject": "DOLIPRANE", "subject_type": "DRUG",
            "relation": "HAS_MAX_DOSE", "object": "4g",
            "object_type": "DOSAGE_RULE",
            "source_doc": source_doc,
            "source_authority": source_authority,
            "source_chunk_id": None,
            "description": "", "severity": None,
            "confidence": 1.0, "hop": 1,
        }

    def test_keeps_better_authority(self):
        facts = [self._fact("ANPP_RCP", "rcp.pdf"),
                 self._fact("NON_OFFICIEL", "blog.html")]
        kept, dropped = dedupe_keep_best(facts)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["source_doc"], "rcp.pdf")
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]["source_doc"], "blog.html")

    def test_keeps_first_when_equal_authority(self):
        facts = [self._fact("ANPP_RCP", "a.pdf"),
                 self._fact("ANPP_RCP", "b.pdf")]
        kept, dropped = dedupe_keep_best(facts)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(dropped), 1)

    def test_distinct_objects_not_deduped(self):
        f1 = self._fact("ANPP_RCP"); f1["object"] = "4g"
        f2 = self._fact("ANPP_RCP"); f2["object"] = "3g"
        kept, dropped = dedupe_keep_best([f1, f2])
        self.assertEqual(len(kept), 2)  # كلاهما يبقى — التعارض ليس هنا
        self.assertEqual(len(dropped), 0)

    def test_case_and_whitespace_duplicates_are_deduped(self):
        f1 = self._fact("ANPP_RCP")
        f1["subject"] = " Doliprane "
        f1["object"] = "4g"
        f2 = self._fact("ANPP_RCP")
        f2["subject"] = "doliprane"
        f2["object"] = "4G"
        kept, dropped = dedupe_keep_best([f1, f2])
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(dropped), 1)

    def test_higher_confidence_wins_equal_authority(self):
        f1 = self._fact("ANPP_RCP")
        f1["confidence"] = 0.4
        f2 = self._fact("ANPP_RCP")
        f2["confidence"] = 0.9
        kept, dropped = dedupe_keep_best([f1, f2])
        self.assertEqual(kept[0]["confidence"], 0.9)
        self.assertEqual(dropped[0]["confidence"], 0.4)


class TestDetectConflicts(unittest.TestCase):

    def _fact(
        self,
        relation,
        obj,
        authority="ANPP_RCP",
        source_doc="src",
        collection_date=None,
        confidence=1.0,
    ):
        return {
            "subject": "DOLIPRANE", "subject_type": "DRUG",
            "relation": relation, "object": obj,
            "object_type": "X",
            "source_doc": source_doc, "source_authority": authority,
            "collection_date": collection_date,
            "source_chunk_id": None, "description": "",
            "severity": None, "confidence": confidence, "hop": 1,
        }

    def test_single_valued_conflict_detected(self):

        facts = [self._fact("HAS_MAX_DOSE", "4g"),
                 self._fact("HAS_MAX_DOSE", "3g")]
        conflicts = detect_conflicts(facts)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["relation"], "HAS_MAX_DOSE")

    def test_conflicting_doses_resolved_with_sources_dates_and_rule(self):
        facts = [
            self._fact(
                "HAS_MAX_DOSE",
                "4 g/jour",
                authority="ANPP_RCP",
                source_doc="01_paracetamol/2_2/001_DOLIPRANE.json",
                collection_date="2026-11-10",
                confidence=0.9,
            ),
            self._fact(
                "HAS_MAX_DOSE",
                "3 g/jour",
                authority="PROFESSIONNEL_ALGERIEN",
                source_doc="01_paracetamol/1_1/009_DOLIPRANE.json",
                collection_date="2025-06-01",
                confidence=1.0,
            ),
        ]

        conflict = detect_conflicts(facts)[0]

        self.assertEqual(conflict["value_a"], "4 g/jour")
        self.assertEqual(conflict["value_b"], "3 g/jour")
        self.assertEqual(conflict["winner"], "4 g/jour")
        self.assertEqual(conflict["rule"], "P1_SOURCE_AUTHORITY")
        self.assertEqual(
            conflict["sources"],
            [
                "01_paracetamol/2_2/001_DOLIPRANE.json",
                "01_paracetamol/1_1/009_DOLIPRANE.json",
            ],
        )
        self.assertEqual(conflict["dates"], ["2026-11-10", "2025-06-01"])

    def test_equal_authority_uses_most_recent_collection_date(self):
        facts = [
            self._fact(
                "HAS_MAX_DOSE",
                "4 g/jour",
                source_doc="a.json",
                collection_date="2026-11-10",
            ),
            self._fact(
                "HAS_MAX_DOSE",
                "3 g/jour",
                source_doc="b.json",
                collection_date="2025-06-01",
            ),
        ]

        conflict = detect_conflicts(facts)[0]

        self.assertEqual(conflict["winner"], "4 g/jour")
        self.assertEqual(conflict["rule"], "P2_COLLECTION_DATE")

    def test_full_tie_is_reported_as_open_p5_conflict(self):
        facts = [
            self._fact("HAS_MAX_DOSE", "4 g/jour", source_doc="a.json"),
            self._fact("HAS_MAX_DOSE", "3 g/jour", source_doc="b.json"),
        ]

        conflict = detect_conflicts(facts)[0]

        self.assertIsNone(conflict["winner"])
        self.assertEqual(conflict["rule"], "P5_UNRESOLVED")
        notice = format_conflict_notice([conflict], "fr")
        self.assertIn("P5_UNRESOLVED", notice)
        self.assertIn("désaccord reste ouvert", notice)

    def test_multi_valued_no_conflict(self):

        facts = [self._fact("TREATS", "Fièvre"),
                 self._fact("TREATS", "Céphalées")]
        conflicts = detect_conflicts(facts)
        self.assertEqual(len(conflicts), 0)

    def test_same_value_no_conflict(self):

        facts = [self._fact("HAS_MAX_DOSE", "4g"),
                 self._fact("HAS_MAX_DOSE", "4g")]
        conflicts = detect_conflicts(facts)
        self.assertEqual(len(conflicts), 0)



class TestApplyRules(unittest.TestCase):

    def test_nominal_case_not_abstained(self):
        result = apply_rules([ROW_OK], ENTITY_OK)
        self.assertFalse(result["abstained"])
        self.assertGreater(len(result["kept"]), 0)
        self.assertIsNone(result["reason"])

    def test_no_entities_abstains(self):
        result = apply_rules([ROW_OK], [])
        self.assertTrue(result["abstained"])
        self.assertEqual(result["reason"], "no_entity_resolved")

    def test_ambiguous_entities_abstain(self):
        ambiguous = [
            {"id": "a", "name": "PARACÉTAMOL", "entity_type": "ACTIVE_INGREDIENT"},
            {"id": "b", "name": "PARACÉTAMOL", "entity_type": "DRUG"},
        ]
        result = apply_rules([ROW_OK], ambiguous)
        self.assertTrue(result["abstained"])
        self.assertIn("ambiguous", result["reason"])

    def test_no_facts_abstains(self):
        result = apply_rules([], ENTITY_OK)
        self.assertTrue(result["abstained"])
        self.assertEqual(result["reason"], "no_facts_retrieved")

    def test_trace_is_recorded(self):
        result = apply_rules([ROW_OK], ENTITY_OK)
        self.assertGreater(len(result["rules_applied"]), 0)
        self.assertTrue(any("R0" in r for r in result["rules_applied"]))
        self.assertTrue(any("R1" in r for r in result["rules_applied"]))


if __name__ == "__main__":
    unittest.main()
