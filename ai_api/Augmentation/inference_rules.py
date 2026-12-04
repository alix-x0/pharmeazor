from __future__ import annotations
from typing import Any

SINGLE_VALUED_RELATIONS = {
    "HAS_MAX_DOSE",
    "HAS_POSOLOGY",
    "HAS_DOSAGE_FORM",
    "MANUFACTURED_BY",
}

SOURCE_AUTHORITY_RANK = {
    "ANPP_RCP": 1,
    "NOMENCLATURE_OFFICIELLE": 2,
    "INSTITUTIONNEL_ETRANGER": 3,
    "PROFESSIONNEL_ALGERIEN": 4,
    "NON_OFFICIEL": 5,
}
# constant (to evoid massive size prompts )
MAX_FACTS_TO_LLM = 40


def _auth_val(authority: Any) -> int:
    if isinstance(authority, int):
        return authority
    if isinstance(authority, str):
        return SOURCE_AUTHORITY_RANK.get(authority, 99)
    return 99 


def _safe_float(value: Any, default: float = 1.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_props(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _dedupe_key(fact: dict) -> tuple[str, str, str]:
    return (
        str(fact.get("subject", "")).strip().casefold(),
        str(fact.get("relation", "")).strip().upper(),
        str(fact.get("object", "")).strip().casefold(),
    )


def rows_to_facts(rows: list[dict]) -> list[dict]:
    facts: list[dict] = []

    for row in rows:
        p1 = _safe_props(row.get("r1_props"))
        facts.append({
            "subject":      row.get("start_name", ""),
            "subject_type": row.get("start_type", ""),
            "relation":     row.get("r1_type", ""),
            "object":       row.get("mid_name", ""),
            "object_type":  row.get("mid_type", ""),
            "source_doc":        p1.get("source_doc"),
            "source_chunk_id":   p1.get("source_chunk_id"),
            "source_authority":  p1.get("source_authority"),
            "description":       p1.get("description", ""),
            "severity":          p1.get("severity"),
            "confidence":        _safe_float(p1.get("confidence")),
            "hop": 1,
        })

        if row.get("r2_type") and row.get("end_name"):
            p2 = _safe_props(row.get("r2_props"))
            facts.append({
                "subject":      row.get("mid_name", ""),
                "subject_type": row.get("mid_type", ""),
                "relation":     row.get("r2_type", ""),
                "object":       row.get("end_name", ""),
                "object_type":  row.get("end_type", ""),
                "source_doc":        p2.get("source_doc"),
                "source_chunk_id":   p2.get("source_chunk_id"),
                "source_authority":  p2.get("source_authority"),
                "description":       p2.get("description", ""),
                "severity":          p2.get("severity"),
                "confidence":        _safe_float(p2.get("confidence")),
                "hop": 2,
            })

    return facts

def dedupe_keep_best(facts: list[dict]) -> tuple[list[dict], list[dict]]:
    seen: dict[tuple, dict] = {}
    dropped: list[dict] = []

    for f in facts:
        key = _dedupe_key(f)

        if key not in seen:
            seen[key] = f
        else:
            existing = seen[key]
            authority_rank = _auth_val(f.get("source_authority"))
            existing_rank = _auth_val(existing.get("source_authority"))
            confidence = _safe_float(f.get("confidence"))
            existing_confidence = _safe_float(existing.get("confidence"))
            if (
                authority_rank < existing_rank
                or (
                    authority_rank == existing_rank
                    and confidence > existing_confidence
                )
            ):
                dropped.append(existing)
                seen[key] = f
            else:
                dropped.append(f)

    return list(seen.values()), dropped

def detect_conflicts(facts: list[dict]) -> list[dict]:
    conflicts: list[dict] = []


    grouped: dict[tuple, list[dict]] = {}
    for f in facts:
        grouped.setdefault((f["subject"], f["relation"]), []).append(f)

    for (subject, relation), items in grouped.items():
        if relation not in SINGLE_VALUED_RELATIONS:
            continue 

        distinct_objects = {i["object"] for i in items}
        if len(distinct_objects) > 1:
            conflicts.append({
                "subject":          subject,
                "relation":         relation,
                "candidates":       sorted(distinct_objects),
                "reason":           (
                    f"The relation : '{relation}' is single valued but we found "
                    f"{len(distinct_objects)} diffrent values "
                ),
            })

    return conflicts



def apply_rules(rows: list[dict], entities: list[dict]) -> dict:
    rules_applied: list[str] = []

    facts = rows_to_facts(rows)
    rules_applied.append(f"R0_flatten: {len(facts)} Fact from {len(rows)} row ")

    if not entities:
        return {
            "kept": [],
            "dropped": facts,
            "conflicts": [],
            "abstained": True,
            "reason": "no_entity_resolved",
            "rules_applied": rules_applied + ["R5_abstain: No entity found in the question"],
        }

    distinct_entities = {
        (
            str(e.get("id", "")).strip().casefold(),
            str(e.get("name", "")).strip().casefold(),
            str(e.get("entity_type", "")).strip().upper(),
        )
        for e in entities
    }
    if len(distinct_entities) > 1:
        names = list(dict.fromkeys(str(e.get("name", "?")) for e in entities))
        return {
            "kept": [],
            "dropped": facts,
            "conflicts": [],
            "abstained": True,
            "reason": f"ambiguous: {names}",
            "rules_applied": rules_applied + ["R6_abstain: Multiple entities ask for a well explaination"],
        }

    kept, dropped = dedupe_keep_best(facts)
    rules_applied.append(
        f"R1_dedupe: we kept {len(kept)}، and dropped {len(dropped)}"
    )

    conflicts = detect_conflicts(kept)
    rules_applied.append(
        f"R2_conflicts: we detected {len(conflicts)} conflict"
    )

    if not kept:
        return {
            "kept": [],
            "dropped": dropped,
            "conflicts": conflicts,
            "abstained": True,
            "reason": "no_facts_retrieved",
            "rules_applied": rules_applied + ["R7_abstain: No facts to use "],
        }

    if len(kept) > MAX_FACTS_TO_LLM:
        dropped = dropped + kept[MAX_FACTS_TO_LLM:]
        kept = kept[:MAX_FACTS_TO_LLM]

    return {
        "kept":        kept,
        "dropped":     dropped,
        "conflicts":   conflicts,
        "abstained":   False,
        "reason":      None,
        "rules_applied": rules_applied,
    }