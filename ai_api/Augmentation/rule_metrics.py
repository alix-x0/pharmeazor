"""Aggregatable telemetry for Pharmeazor inference and RAG rules.

The rule engines already emit a human-readable ``rules_applied`` list per
request. That list is useful in a response, but it cannot be summed across an
evaluation. This module provides a tiny, dependency-free counter format shared
by ``inference_rules.apply_rules``, ``rules.apply_rag_hit_rules`` and
``rules.apply_numeric_verification``.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List


RULE_IDS: tuple[str, ...] = (
    "R0_flatten",
    "R1_dedupe",
    "R2_conflicts",
    "R3_chains",
    "R4_chain_conflicts",
    "R5_abstain_no_entity",
    "R6_abstain_ambiguous_entity",
    "R7_abstain_no_facts",
    "RAG_R1_authority",
    "RAG_R2_conflicts",
    "RAG_R3_abstain_no_authoritative_hit",
    "NUMERIC_VERIFY",
)


def new_counters() -> Dict[str, int]:
    """Return an empty counter mapping with known rule identifiers."""
    return {rule_id: 0 for rule_id in RULE_IDS}


def record(counters: Dict[str, int], rule_id: str, amount: int = 1) -> None:
    """Increment a rule counter, creating the key when a new rule appears."""
    counters[rule_id] = counters.get(rule_id, 0) + amount


def merge_counters(*counter_sets: Iterable[Dict[str, int]]) -> Dict[str, int]:
    """Sum several per-request counter mappings."""
    merged = new_counters()
    for counters in counter_sets:
        for rule_id, value in (counters or {}).items():
            merged[rule_id] = merged.get(rule_id, 0) + int(value)
    return merged


def summarize_rule_runs(
    counters: Iterable[Dict[str, int]],
    stats: Iterable[Dict[str, Dict[str, Any]]] | None = None,
    total_requests: int | None = None,
) -> Dict[str, Any]:
    """Aggregate per-request counters and statistics for a report."""
    counter_list = list(counters or [])
    stats_list = list(stats or [])

    totals = merge_counters(*counter_list)
    numeric_totals: Dict[str, Dict[str, float]] = {}
    for stat_set in stats_list:
        for rule_id, values in (stat_set or {}).items():
            bucket = numeric_totals.setdefault(rule_id, {})
            for key, value in (values or {}).items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    bucket[key] = bucket.get(key, 0) + value

    requests = total_requests if total_requests is not None else len(counter_list)
    return {
        "total_requests": requests,
        "triggered": {
            rule_id: count for rule_id, count in totals.items() if count > 0
        },
        "counters": totals,
        "stats": numeric_totals,
        "trigger_rate": {
            rule_id: (round(count / requests, 4) if requests else 0.0)
            for rule_id, count in totals.items()
        },
    }


def flatten_rule_events(counter_rows: Iterable[Dict[str, int]]) -> List[Dict[str, Any]]:
    """Convert per-request counters into a flat list of (rule, request) events."""
    events: List[Dict[str, Any]] = []
    for index, counters in enumerate(counter_rows or []):
        for rule_id, count in (counters or {}).items():
            for _ in range(int(count)):
                events.append({"request_index": index, "rule": rule_id})
    return events


__all__ = [
    "RULE_IDS",
    "flatten_rule_events",
    "merge_counters",
    "new_counters",
    "record",
    "summarize_rule_runs",
]
