"""
Pharmeazor Knowledge Graph - Validator & Source Reconciliation Engine
=====================================================================
Implements CDC-mandated verification and reconciliation checks:
- CDC Fonct. 5 (Réconcilier les sources): Detects disagreements across sources
  (e.g., differing interaction severities, conflicting doses/claims), retains
  the highest-authority source (lowest SourceAuthority integer), and flags
  the conflicting source explicitly.
- CDC Fonct. 4 (Contrôle des chiffres): Deterministic check verifying that
  every number/dose in a generated answer appears verbatim in the cited text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence

from ai_api.Retrieval.knowledge_graph.graph_retriever import GraphFact, GraphRetrievalResult
from ai_api.Retrieval.knowledge_graph.ontology import SourceAuthority


_AUTHORITY_LABELS: Dict[int, str] = {
    SourceAuthority.ANPP_RCP.value: "ANPP RCP / Notice officielle (Algérie)",
    SourceAuthority.NOMENCLATURE_OFFICIELLE.value: "Nomenclature officielle (Ministère)",
    SourceAuthority.INSTITUTIONNEL_ETRANGER.value: "Référence institutionnelle étrangère (ANSM/BDPM/DailyMed/EMA)",
    SourceAuthority.PROFESSIONNEL_ALGERIEN.value: "Site professionnel algérien (source secondaire)",
    SourceAuthority.NON_OFFICIEL.value: "Source non officielle (à écarter)",
}


@dataclass
class ConflictReport:
    """Represents a detected disagreement between sources on a clinical fact."""

    subject: str
    relation_type: str
    object_name: str
    conflict_kind: str  # e.g. "severity_mismatch", "dose_mismatch", "multi_source_divergence"
    retained_value: str
    retained_authority: Optional[int]
    conflicting_values: List[str] = field(default_factory=list)
    source_docs: List[str] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "subject": self.subject,
            "relation_type": self.relation_type,
            "object_name": self.object_name,
            "conflict_kind": self.conflict_kind,
            "retained_value": self.retained_value,
            "retained_authority": self.retained_authority,
            "conflicting_values": list(self.conflicting_values),
            "source_docs": list(self.source_docs),
            "message": self.message,
        }


@dataclass
class NumericCheckResult:
    """Result of deterministic number-grounding verification (CDC Fonct. 4)."""

    passed: bool
    checked_numbers: List[str] = field(default_factory=list)
    ungrounded_numbers: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "checked_numbers": list(self.checked_numbers),
            "ungrounded_numbers": list(self.ungrounded_numbers),
        }


def _extract_numbers(text: str) -> List[str]:
    """Extract normalized numeric tokens (doses, thresholds, durations) from text."""
    if not text:
        return []
    raw = re.findall(r"\b\d+(?:[.,]\d+)?\b", text)
    return [tok.replace(",", ".") for tok in raw]


class GraphValidator:
    """Validates graph facts for source conflicts and numeric grounding."""

    @staticmethod
    def authority_label(authority: Optional[int]) -> str:
        if authority is None:
            return "Autorité inconnue"
        return _AUTHORITY_LABELS.get(authority, f"Niveau {authority}")

    def detect_conflicts(self, facts: Iterable[GraphFact]) -> List[ConflictReport]:
        """
        Detects disagreements across sources on GraphFact items (CDC Fonct. 5).
        Checks for differing interaction severities or differing numeric values
        in multi-source evidence_texts.
        """
        conflicts: List[ConflictReport] = []

        for fact in facts:
            # 1. Interaction severity disagreement across sources
            unique_sevs = list(dict.fromkeys(s for s in fact.severities if s))
            if len(unique_sevs) > 1:
                retained = fact.severity or unique_sevs[0]
                others = [s for s in unique_sevs if s != retained]
                auth_lbl = self.authority_label(fact.source_authority)
                conflicts.append(
                    ConflictReport(
                        subject=fact.subject,
                        relation_type=fact.relation_type,
                        object_name=fact.object,
                        conflict_kind="severity_mismatch",
                        retained_value=retained,
                        retained_authority=fact.source_authority,
                        conflicting_values=others,
                        source_docs=list(fact.source_docs),
                        message=(
                            f"Désaccord détecté sur {fact.subject} / {fact.object} : "
                            f"'{retained}' retenu ({auth_lbl}), "
                            f"autre(s) niveau(x) signalé(s) : {', '.join(others)}."
                        ),
                    )
                )

            # 2. Numeric dose/threshold disagreement across evidence_texts (e.g., HAS_MAX_DOSE / HAS_POSOLOGY)
            if fact.relation_type in {"HAS_MAX_DOSE", "HAS_POSOLOGY"} and len(fact.evidence_texts) > 1:
                num_sets = [tuple(sorted(set(_extract_numbers(txt)))) for txt in fact.evidence_texts if _extract_numbers(txt)]
                unique_num_sets = list(dict.fromkeys(num_sets))
                if len(unique_num_sets) > 1:
                    auth_lbl = self.authority_label(fact.source_authority)
                    retained_nums = ", ".join(unique_num_sets[0])
                    other_nums = [", ".join(ns) for ns in unique_num_sets[1:]]
                    conflicts.append(
                        ConflictReport(
                            subject=fact.subject,
                            relation_type=fact.relation_type,
                            object_name=fact.object,
                            conflict_kind="dose_mismatch",
                            retained_value=retained_nums,
                            retained_authority=fact.source_authority,
                            conflicting_values=other_nums,
                            source_docs=list(fact.source_docs),
                            message=(
                                f"Désaccord posologique détecté pour {fact.subject} : "
                                f"valeurs [{retained_nums}] retenues ({auth_lbl}), "
                                f"autre(s) valeur(s) signalée(s) : {'; '.join(other_nums)}."
                            ),
                        )
                    )

        return conflicts

    def verify_numeric_grounding(
        self,
        answer_text: str,
        cited_passages: Sequence[str],
    ) -> NumericCheckResult:
        """
        CDC Fonct. 4: Verifies every number in answer_text appears verbatim
        in at least one cited passage. Unmatched numbers are flagged.
        """
        answer_nums = _extract_numbers(answer_text)
        if not answer_nums:
            return NumericCheckResult(passed=True, checked_numbers=[], ungrounded_numbers=[])

        passage_nums = set()
        for passage in cited_passages:
            passage_nums.update(_extract_numbers(passage))

        ungrounded: List[str] = []
        for num in answer_nums:
            if num not in passage_nums and num not in ungrounded:
                ungrounded.append(num)

        return NumericCheckResult(
            passed=len(ungrounded) == 0,
            checked_numbers=answer_nums,
            ungrounded_numbers=ungrounded,
        )

    def validate_retrieval_result(self, result: GraphRetrievalResult) -> Dict[str, Any]:
        """Runs conflict detection on a GraphRetrievalResult."""
        conflicts = self.detect_conflicts(result.facts)
        return {
            "query": result.query,
            "facts_checked": len(result.facts),
            "conflicts_found": len(conflicts),
            "conflicts": [c.to_dict() for c in conflicts],
        }


__all__ = [
    "ConflictReport",
    "NumericCheckResult",
    "GraphValidator",
]
