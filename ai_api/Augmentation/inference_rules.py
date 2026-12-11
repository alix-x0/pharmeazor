from __future__ import annotations
from typing import Any

from ai_api.Augmentation.rule_metrics import new_counters, record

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

SOURCE_NAME_TO_AUTHORITY: dict[str, tuple[int, str]] = {
    "anpp": (1, "ANPP_RCP"),
    "anpp_rcp": (1, "ANPP_RCP"),
    "rcp": (1, "ANPP_RCP"),
    "nomenclature": (2, "NOMENCLATURE_OFFICIELLE"),
    "nomenclature_officielle": (2, "NOMENCLATURE_OFFICIELLE"),
    "mip": (2, "NOMENCLATURE_OFFICIELLE"),
    "ansm": (3, "INSTITUTIONNEL_ETRANGER"),
    "bdpm": (3, "INSTITUTIONNEL_ETRANGER"),
    "dailymed": (3, "INSTITUTIONNEL_ETRANGER"),
    "ema": (3, "INSTITUTIONNEL_ETRANGER"),
    "institutionnel_etranger": (3, "INSTITUTIONNEL_ETRANGER"),
    "pharmnet": (4, "PROFESSIONNEL_ALGERIEN"),
    "med_algerie": (4, "PROFESSIONNEL_ALGERIEN"),
    "medalgerie": (4, "PROFESSIONNEL_ALGERIEN"),
    "dzair-pharma": (4, "PROFESSIONNEL_ALGERIEN"),
    "dzair_pharma": (4, "PROFESSIONNEL_ALGERIEN"),
    "professionnel_algerien": (4, "PROFESSIONNEL_ALGERIEN"),
    "non_officiel": (5, "NON_OFFICIEL"),
}


def normalize_source_authority(source: Any) -> tuple[int, str]:
    """Map a source name or authority level to (rank, canonical_authority_label)."""
    if isinstance(source, int):
        for label, rank in SOURCE_AUTHORITY_RANK.items():
            if rank == source:
                return rank, label
        return source, f"RANK_{source}"
    if not isinstance(source, str) or not source.strip():
        return 99, "UNKNOWN"

    raw = source.strip()
    upper = raw.upper()
    if upper in SOURCE_AUTHORITY_RANK:
        return SOURCE_AUTHORITY_RANK[upper], upper

    lower = raw.lower().replace(" ", "_")
    if lower in SOURCE_NAME_TO_AUTHORITY:
        return SOURCE_NAME_TO_AUTHORITY[lower]

    for key, pair in SOURCE_NAME_TO_AUTHORITY.items():
        if key in lower:
            return pair
    return 99, "UNKNOWN"
# constant (to evoid massive size prompts )
MAX_FACTS_TO_LLM = 40
MAX_CHAINS_TO_LLM = 20


def _auth_val(authority: Any) -> int:
    rank, _ = normalize_source_authority(authority)
    return rank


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



def _entity_identity(entity: dict) -> tuple[str, str, str]:
    return (
        str(entity.get("id", "")).strip().casefold(),
        str(entity.get("name", "")).strip().casefold(),
        str(entity.get("entity_type", "")).strip().upper(),
    )


def _has_ambiguous_entities(entities: list[dict]) -> tuple[bool, list[str]]:
    """
    Detect true entity ambiguity without blocking multi-drug queries.
    - If entities carry `matched_keyword` / `query_term`, only abstain when a single
      keyword resolves to multiple distinct entities.
    - Otherwise, preserve legacy behavior: abstain when >1 distinct entity is present.
    """
    has_keyword_tags = any(
        bool(e.get("matched_keyword") or e.get("query_term")) for e in entities
    )
    if not has_keyword_tags:
        distinct = {_entity_identity(e) for e in entities}
        if len(distinct) > 1:
            names = list(dict.fromkeys(str(e.get("name", "?")) for e in entities))
            return True, names
        return False, []

    by_keyword: dict[str, set[tuple[str, str, str]]] = {}
    names_by_keyword: dict[str, list[str]] = {}
    for e in entities:
        kw = str(e.get("matched_keyword") or e.get("query_term") or "").strip().casefold()
        by_keyword.setdefault(kw, set()).add(_entity_identity(e))
        names_by_keyword.setdefault(kw, []).append(str(e.get("name", "?")))

    for kw, distinct in by_keyword.items():
        if len(distinct) > 1:
            names = list(dict.fromkeys(names_by_keyword[kw]))
            return True, names
    return False, []


def _format_chain_summary(hops: list[dict]) -> str:
    if not hops:
        return ""
    parts = [str(hops[0].get("subject", ""))]
    for hop in hops:
        parts.append(f"-[{hop.get('relation', '')}]-> {hop.get('object', '')}")
    return " ".join(parts)


def paths_to_chains(paths: list[Any]) -> list[dict]:
    """Normalize multi-hop Neo4j path records into structured reasoning chains."""
    chains: list[dict] = []
    for raw_path in paths:
        raw_hops = raw_path.get("hops", []) if isinstance(raw_path, dict) else raw_path
        if not isinstance(raw_hops, list) or not raw_hops:
            continue

        hops: list[dict] = []
        for h in raw_hops:
            if not isinstance(h, dict):
                continue
            hops.append({
                "subject": str(h.get("subject", "")).strip(),
                "subject_type": str(h.get("subject_type", "")).strip(),
                "relation": str(h.get("relation", "")).strip().upper(),
                "object": str(h.get("object", "")).strip(),
                "object_type": str(h.get("object_type", "")).strip(),
                "source_doc": h.get("source_doc"),
                "source_chunk_id": h.get("source_chunk_id"),
                "source_authority": h.get("source_authority"),
                "description": h.get("description", ""),
                "severity": h.get("severity"),
                "confidence": _safe_float(h.get("confidence")),
            })

        if not hops:
            continue

        weakest_authority = max(
            _auth_val(h.get("source_authority") or h.get("source_doc"))
            for h in hops
        )
        min_confidence = min(_safe_float(h.get("confidence")) for h in hops)
        has_full_provenance = all(bool(h.get("source_doc")) for h in hops)
        sources = list(dict.fromkeys(str(h["source_doc"]) for h in hops if h.get("source_doc")))
        severities = list(dict.fromkeys(str(h["severity"]) for h in hops if h.get("severity")))

        chains.append({
            "start": hops[0]["subject"],
            "end": hops[-1]["object"],
            "relations": [h["relation"] for h in hops],
            "num_hops": len(hops),
            "hops": hops,
            "sources": sources,
            "severities": severities,
            "weakest_authority": weakest_authority,
            "min_confidence": min_confidence,
            "has_full_provenance": has_full_provenance,
            "summary": _format_chain_summary(hops),
        })

    return chains


def filter_and_dedupe_chains(chains: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Keep only multi-step chains with full per-hop provenance, deduplicating identical
    (start, relations, end) paths by strongest weakest-hop authority then confidence.
    """
    seen: dict[tuple, dict] = {}
    dropped: list[dict] = []

    for chain in chains:
        if not chain.get("has_full_provenance"):
            dropped.append(chain)
            continue

        key = (
            str(chain.get("start", "")).strip().casefold(),
            tuple(chain.get("relations", [])),
            str(chain.get("end", "")).strip().casefold(),
        )
        if key not in seen:
            seen[key] = chain
            continue

        existing = seen[key]
        if (
            chain["weakest_authority"] < existing["weakest_authority"]
            or (
                chain["weakest_authority"] == existing["weakest_authority"]
                and chain["min_confidence"] > existing["min_confidence"]
            )
        ):
            dropped.append(existing)
            seen[key] = chain
        else:
            dropped.append(chain)

    kept = sorted(
        seen.values(),
        key=lambda c: (c["weakest_authority"], c["num_hops"], -c["min_confidence"]),
    )
    return kept, dropped


def detect_chain_conflicts(chains: list[dict]) -> list[dict]:
    """Detect severity or target-value conflicts across multi-step chains."""
    conflicts: list[dict] = []
    grouped: dict[tuple[str, str], list[dict]] = {}

    for chain in chains:
        key = (
            str(chain.get("start", "")).strip().casefold(),
            str(chain.get("end", "")).strip().casefold(),
        )
        grouped.setdefault(key, []).append(chain)

    for (start_key, end_key), items in grouped.items():
        severities = sorted({sev for c in items for sev in c.get("severities", [])})
        if len(severities) > 1:
            conflicts.append({
                "start": items[0]["start"],
                "end": items[0]["end"],
                "candidates": severities,
                "reason": (
                    f"Multi-step chains between '{start_key}' and '{end_key}' report "
                    f"conflicting severities: {severities}"
                ),
            })

    return conflicts


def apply_rules(
    rows: list[dict],
    entities: list[dict],
    paths: list[Any] | None = None,
) -> dict:
    rules_applied: list[str] = []
    counters = new_counters()
    rule_stats: dict[str, dict[str, Any]] = {}

    facts = rows_to_facts(rows)
    record(counters, "R0_flatten")
    rule_stats["R0_flatten"] = {"rows": len(rows), "facts": len(facts)}
    rules_applied.append(f"R0_flatten: {len(facts)} Fact from {len(rows)} row ")

    if not entities:
        record(counters, "R5_abstain_no_entity")
        rule_stats["R5_abstain_no_entity"] = {"facts_dropped": len(facts)}
        return {
            "kept": [],
            "dropped": facts,
            "conflicts": [],
            "chains": [],
            "chain_conflicts": [],
            "abstained": True,
            "reason": "no_entity_resolved",
            "rules_applied": rules_applied + ["R5_abstain: No entity found in the question"],
            "rule_counters": counters,
            "rule_stats": rule_stats,
        }

    is_ambiguous, ambiguous_names = _has_ambiguous_entities(entities)
    if is_ambiguous:
        record(counters, "R6_abstain_ambiguous_entity")
        rule_stats["R6_abstain_ambiguous_entity"] = {
            "facts_dropped": len(facts),
            "ambiguous_entities": len(ambiguous_names),
        }
        return {
            "kept": [],
            "dropped": facts,
            "conflicts": [],
            "chains": [],
            "chain_conflicts": [],
            "abstained": True,
            "reason": f"ambiguous: {ambiguous_names}",
            "rules_applied": rules_applied + ["R6_abstain: Multiple entities ask for a well explaination"],
            "rule_counters": counters,
            "rule_stats": rule_stats,
        }

    kept, dropped = dedupe_keep_best(facts)
    record(counters, "R1_dedupe")
    rule_stats["R1_dedupe"] = {"kept": len(kept), "dropped": len(dropped)}
    rules_applied.append(
        f"R1_dedupe: we kept {len(kept)}، and dropped {len(dropped)}"
    )

    conflicts = detect_conflicts(kept)
    record(counters, "R2_conflicts")
    rule_stats["R2_conflicts"] = {"conflicts": len(conflicts)}
    rules_applied.append(
        f"R2_conflicts: we detected {len(conflicts)} conflict"
    )

    kept_chains: list[dict] = []
    chain_conflicts: list[dict] = []
    if paths:
        raw_chains = paths_to_chains(paths)
        kept_chains, dropped_chains = filter_and_dedupe_chains(raw_chains)
        chain_conflicts = detect_chain_conflicts(kept_chains)
        record(counters, "R3_chains")
        rule_stats["R3_chains"] = {
            "kept": len(kept_chains),
            "dropped": len(dropped_chains),
        }
        rules_applied.append(
            f"R3_chains: kept {len(kept_chains)} multi-hop chain(s), dropped {len(dropped_chains)}"
        )
        if chain_conflicts:
            record(counters, "R4_chain_conflicts")
            rule_stats["R4_chain_conflicts"] = {"conflicts": len(chain_conflicts)}
            rules_applied.append(
                f"R4_chain_conflicts: detected {len(chain_conflicts)} chain conflict(s)"
            )

    if not kept and not kept_chains:
        record(counters, "R7_abstain_no_facts")
        rule_stats["R7_abstain_no_facts"] = {"facts_kept": 0}
        return {
            "kept": [],
            "dropped": dropped,
            "conflicts": conflicts,
            "chains": [],
            "chain_conflicts": chain_conflicts,
            "abstained": True,
            "reason": "no_facts_retrieved",
            "rules_applied": rules_applied + ["R7_abstain: No facts to use "],
            "rule_counters": counters,
            "rule_stats": rule_stats,
        }

    if len(kept) > MAX_FACTS_TO_LLM:
        dropped = dropped + kept[MAX_FACTS_TO_LLM:]
        kept = kept[:MAX_FACTS_TO_LLM]

    if len(kept_chains) > MAX_CHAINS_TO_LLM:
        kept_chains = kept_chains[:MAX_CHAINS_TO_LLM]

    return {
        "kept":            kept,
        "dropped":         dropped,
        "conflicts":       conflicts,
        "chains":          kept_chains,
        "chain_conflicts": chain_conflicts,
        "abstained":       False,
        "reason":          None,
        "rules_applied":   rules_applied,
        "rule_counters":   counters,
        "rule_stats":      rule_stats,
    }