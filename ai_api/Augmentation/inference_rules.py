from __future__ import annotations

from datetime import date as _date
from typing import Any

from ai_api.Augmentation.rule_metrics import new_counters, record
from ai_api.provenance import build_fact_version, unique_versions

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


# ---------------------------------------------------------------------------
# Conflict resolution policy P1–P5
#
# A conflict is never resolved silently: every response carries both candidate
# values, their sources and dates, the winning value (or null) and the rule that
# decided it. P5 means no policy can separate the candidates, so both stay
# visible in the answer.
# ---------------------------------------------------------------------------

CONFLICT_POLICIES: tuple[dict[str, str], ...] = (
    {
        "id": "P1",
        "name": "SOURCE_AUTHORITY",
        "description": (
            "The lower source-authority rank wins (ANPP_RCP=1, "
            "NOMENCLATURE_OFFICIELLE=2, INSTITUTIONNEL_ETRANGER=3, "
            "PROFESSIONNEL_ALGERIEN=4, NON_OFFICIEL=5)."
        ),
    },
    {
        "id": "P2",
        "name": "COLLECTION_DATE",
        "description": "At equal authority, the most recent collection_date wins.",
    },
    {
        "id": "P3",
        "name": "INDEPENDENT_AGREEMENT",
        "description": (
            "At equal authority and date, the value backed by more independent "
            "document versions wins."
        ),
    },
    {
        "id": "P4",
        "name": "CONFIDENCE",
        "description": (
            "At equal authority, date and support, the higher confidence "
            "(or retrieval score) wins."
        ),
    },
    {
        "id": "P5",
        "name": "UNRESOLVED",
        "description": (
            "If every criterion is tied, no value is declared the winner: both "
            "values, sources and dates are reported as an open disagreement."
        ),
    },
)

CONFLICT_POLICY_TEXT = " ".join(
    f"{policy['id']} ({policy['name']}): {policy['description']}"
    for policy in CONFLICT_POLICIES
)


def _date_ordinal(value: Any) -> int:
    """Best-effort ISO-date ordinal used to compare collection dates."""
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        return _date.fromisoformat(text[:10]).toordinal()
    except ValueError:
        return 0


def _claim_preference(claim: dict) -> tuple[int, int, float, float]:
    """Sort key: best authority, most recent date, then confidence/score."""
    return (
        int(claim.get("authority_rank") or 99),
        -_date_ordinal(claim.get("collection_date")),
        -_safe_float(claim.get("confidence"), 0.0),
        -_safe_float(claim.get("score"), 0.0),
    )


def _claim_value(claim: dict) -> str:
    return str(claim.get("value") or "").strip()


def _claim_source(claim: dict) -> str:
    return str(
        claim.get("source")
        or claim.get("source_authority")
        or claim.get("source_doc")
        or "unknown"
    ).strip()


def _claim_date(claim: dict) -> str | None:
    date = str(claim.get("collection_date") or "").strip()
    return date or None


def _claim_label(claim: dict) -> str:
    bits = [_claim_source(claim)]
    claim_date = _claim_date(claim)
    if claim_date:
        bits.append(claim_date)
    return f"'{_claim_value(claim)}' ({', '.join(bits)})"


def _claim_support(claims: list[dict]) -> int:
    identities = {
        (
            str(
                claim.get("source_doc")
                or claim.get("source")
                or claim.get("chunk_id")
                or ""
            ),
            str(claim.get("collection_date") or ""),
        )
        for claim in claims
    }
    identities.discard(("", ""))
    return len(identities)


def _max_confidence(claims: list[dict]) -> float:
    return max((_safe_float(claim.get("confidence"), 0.0) for claim in claims), default=0.0)


def _max_score(claims: list[dict]) -> float:
    return max((_safe_float(claim.get("score"), 0.0) for claim in claims), default=0.0)


def _decide_conflict(
    value_a: str,
    value_b: str,
    claims_a: list[dict],
    claims_b: list[dict],
) -> tuple[str, str | None]:
    """Apply P1→P5 to two competing values and return ``(rule, winner)``."""
    claim_a = min(claims_a, key=_claim_preference)
    claim_b = min(claims_b, key=_claim_preference)
    rank_a = int(claim_a.get("authority_rank") or 99)
    rank_b = int(claim_b.get("authority_rank") or 99)
    if rank_a != rank_b:
        return "P1_SOURCE_AUTHORITY", value_a if rank_a < rank_b else value_b

    date_a = _date_ordinal(claim_a.get("collection_date"))
    date_b = _date_ordinal(claim_b.get("collection_date"))
    if date_a != date_b:
        return "P2_COLLECTION_DATE", value_a if date_a > date_b else value_b

    support_a = _claim_support(claims_a)
    support_b = _claim_support(claims_b)
    if support_a != support_b:
        return "P3_INDEPENDENT_AGREEMENT", value_a if support_a > support_b else value_b

    confidence_a = _max_confidence(claims_a)
    confidence_b = _max_confidence(claims_b)
    if confidence_a != confidence_b:
        return "P4_CONFIDENCE", value_a if confidence_a > confidence_b else value_b

    score_a = _max_score(claims_a)
    score_b = _max_score(claims_b)
    if score_a != score_b:
        return "P4_CONFIDENCE", value_a if score_a > score_b else value_b

    return "P5_UNRESOLVED", None


def _conflict_reason(
    rule: str,
    value_a: str,
    value_b: str,
    claims_a: list[dict],
    claims_b: list[dict],
) -> str:
    claim_a = min(claims_a, key=_claim_preference)
    claim_b = min(claims_b, key=_claim_preference)
    if rule == "P1_SOURCE_AUTHORITY":
        return (
            f"P1 source authority: {_claim_label(claim_a)} wins over "
            f"{_claim_label(claim_b)} because rank "
            f"{int(claim_a.get('authority_rank') or 99)} < "
            f"{int(claim_b.get('authority_rank') or 99)}."
        )
    if rule == "P2_COLLECTION_DATE":
        return (
            f"P2 collection date: {_claim_label(claim_a)} wins over "
            f"{_claim_label(claim_b)} because the collection date is more recent."
        )
    if rule == "P3_INDEPENDENT_AGREEMENT":
        return (
            f"P3 independent agreement: '{value_a}' is backed by "
            f"{_claim_support(claims_a)} version(s) against "
            f"{_claim_support(claims_b)} for '{value_b}'."
        )
    if rule == "P4_CONFIDENCE":
        return (
            f"P4 confidence: '{value_a}' (confidence/score "
            f"{_max_confidence(claims_a):.2f}/{_max_score(claims_a):.2f}) beats "
            f"'{value_b}' (confidence/score "
            f"{_max_confidence(claims_b):.2f}/{_max_score(claims_b):.2f})."
        )
    return (
        f"P5 unresolved: '{value_a}' and '{value_b}' have equal authority, "
        "date, support and confidence; both values are reported and no winner "
        "is declared."
    )


def resolve_value_conflict(claims: list[dict]) -> dict | None:
    """Resolve a set of value claims into the public conflict object.

    ``claims`` items accept ``value``, ``source``, ``source_doc``,
    ``collection_date``, ``authority_rank``, ``confidence``, ``score``,
    ``version_id`` and ``chunk_id``. Returns ``None`` when fewer than two
    distinct values are present.
    """
    grouped: dict[str, list[dict]] = {}
    display_values: dict[str, str] = {}
    for claim in claims or []:
        value = _claim_value(claim)
        if not value:
            continue
        key = value.casefold()
        grouped.setdefault(key, []).append(claim)
        display_values.setdefault(key, value)

    if len(grouped) < 2:
        return None

    representatives = {
        key: min(items, key=_claim_preference) for key, items in grouped.items()
    }
    ordered = sorted(grouped, key=lambda key: _claim_preference(representatives[key]))
    key_a, key_b = ordered[0], ordered[1]
    rule, winner_key = _decide_conflict(
        key_a, key_b, grouped[key_a], grouped[key_b]
    )

    # Present the winner first so ``winner == value_a`` when a winner exists.
    if winner_key == key_b:
        key_a, key_b = key_b, key_a
    value_a = display_values[key_a]
    value_b = display_values[key_b]
    claims_a, claims_b = grouped[key_a], grouped[key_b]
    winner = display_values[winner_key] if winner_key else None

    claim_a = min(claims_a, key=_claim_preference)
    claim_b = min(claims_b, key=_claim_preference)
    return {
        "value_a": value_a,
        "value_b": value_b,
        "sources": [_claim_source(claim_a), _claim_source(claim_b)],
        "dates": [_claim_date(claim_a), _claim_date(claim_b)],
        "winner": winner,
        "rule": rule,
        "policy": next(
            (p["name"] for p in CONFLICT_POLICIES if rule.startswith(p["id"])),
            "UNKNOWN",
        ),
        "reason": _conflict_reason(rule, value_a, value_b, claims_a, claims_b),
        "source_docs": [claim_a.get("source_doc"), claim_b.get("source_doc")],
        "version_ids": [claim_a.get("version_id"), claim_b.get("version_id")],
        "values": sorted(display_values.values()),
    }


def _fact_claim(fact: dict) -> dict:
    """Build a conflict claim from one KG fact."""
    return {
        "value": fact.get("object"),
        "source": fact.get("source_doc"),
        "source_doc": fact.get("source_doc"),
        "source_authority": fact.get("source_authority"),
        "collection_date": fact.get("collection_date"),
        "authority_rank": _auth_val(fact.get("source_authority")),
        "confidence": fact.get("confidence"),
        "version_id": fact.get("version_id"),
    }


def collect_versions(items: list[dict]) -> list[dict]:
    """Deduplicate document versions carried by facts, hits or chain hops."""
    return unique_versions(
        {
            "source_doc": item.get("source_doc"),
            "collection_date": item.get("collection_date"),
            "precision": item.get("collection_date_precision"),
            "version_id": item.get("version_id"),
        }
        for item in items or []
    )


def format_conflict_notice(conflicts: list[dict], language: str = "fr") -> str:
    """Deterministic answer block stating every disagreement and its P1–P5 rule.

    The notice is appended to the model answer so a conflict is never silently
    resolved, even when the LLM forgets to mention it.
    """
    if not conflicts:
        return ""

    if language == "en":
        header = "Source disagreement:"
        verdict_win = "'{winner}' retained under {rule}."
        verdict_open = "No winner ({rule}): the disagreement remains open and both values are reported."
        unknown = "unknown date"
    elif language == "ar":
        header = "اختلاف بين المصادر:"
        verdict_win = "تم اعتماد « {winner} » وفق {rule}."
        verdict_open = "لا يوجد فائز ({rule}): يبقى الاختلاف مفتوحاً وتُعرض القيمتان معاً."
        unknown = "تاريخ غير معروف"
    else:
        header = "Divergences entre sources :"
        verdict_win = "« {winner} » retenu selon {rule}."
        verdict_open = "Aucun gagnant ({rule}) : le désaccord reste ouvert et les deux valeurs sont rapportées."
        unknown = "date inconnue"

    lines: list[str] = []
    for conflict in conflicts:
        value_a = conflict.get("value_a")
        value_b = conflict.get("value_b")
        if value_a is None or value_b is None:
            continue
        sources = list(conflict.get("sources") or [])
        dates = list(conflict.get("dates") or [])
        source_a = sources[0] if len(sources) > 0 and sources[0] else "unknown"
        source_b = sources[1] if len(sources) > 1 and sources[1] else "unknown"
        date_a = dates[0] if len(dates) > 0 and dates[0] else unknown
        date_b = dates[1] if len(dates) > 1 and dates[1] else unknown
        winner = conflict.get("winner")
        rule = conflict.get("rule") or "P5_UNRESOLVED"
        verdict = (
            verdict_win.format(winner=winner, rule=rule)
            if winner
            else verdict_open.format(rule=rule)
        )
        lines.append(
            f"- '{value_a}' ({source_a}, {date_a}) vs '{value_b}' "
            f"({source_b}, {date_b}) — {verdict}"
        )

    if not lines:
        return ""
    return f"{header}\n" + "\n".join(lines)


def _dedupe_key(fact: dict) -> tuple[str, str, str]:
    return (
        str(fact.get("subject", "")).strip().casefold(),
        str(fact.get("relation", "")).strip().upper(),
        str(fact.get("object", "")).strip().casefold(),
    )


def _fact_provenance(props: dict, content: str) -> dict:
    """Extract provenance fields plus the five-component version key."""
    source = props.get("source")
    if props.get("source_authority") is not None:
        # Prefer the canonical authority label so two relations from the same
        # document cannot produce two different version keys for one source.
        _, source = normalize_source_authority(props.get("source_authority"))
    version = build_fact_version(
        source_doc=props.get("source_doc"),
        collection_date=props.get("collection_date"),
        content=content,
        source=source,
        precision=props.get("collection_date_precision"),
        existing_version_id=props.get("version_id"),
    )
    return {
        "source_doc": version["source_doc"],
        "source_chunk_id": props.get("source_chunk_id"),
        "source_authority": props.get("source_authority"),
        "description": content,
        "severity": props.get("severity"),
        "confidence": _safe_float(props.get("confidence")),
        "collection_date": version["collection_date"],
        "collection_date_precision": version["precision"],
        "version_id": version["version_id"],
        "version_key": version["version_key"],
    }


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
            **_fact_provenance(p1, p1.get("description", "")),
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
                **_fact_provenance(p2, p2.get("description", "")),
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
    """Detect single-valued disagreements and resolve each via P1–P5."""
    conflicts: list[dict] = []

    grouped: dict[tuple, list[dict]] = {}
    for f in facts:
        grouped.setdefault((f["subject"], f["relation"]), []).append(f)

    for (subject, relation), items in grouped.items():
        if relation not in SINGLE_VALUED_RELATIONS:
            continue

        distinct_objects = {str(i.get("object") or "").strip() for i in items}
        distinct_objects.discard("")
        if len(distinct_objects) > 1:
            resolution = resolve_value_conflict([_fact_claim(i) for i in items])
            if resolution is None:
                continue
            conflicts.append({
                "subject":          subject,
                "relation":         relation,
                "candidates":       sorted(distinct_objects),
                **resolution,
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
            provenance = _fact_provenance(h, h.get("description", ""))
            hops.append({
                "subject": str(h.get("subject", "")).strip(),
                "subject_type": str(h.get("subject_type", "")).strip(),
                "relation": str(h.get("relation", "")).strip().upper(),
                "object": str(h.get("object", "")).strip(),
                "object_type": str(h.get("object_type", "")).strip(),
                **provenance,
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
        versions = unique_versions(
            {
                "source_doc": h.get("source_doc"),
                "collection_date": h.get("collection_date"),
                "precision": h.get("collection_date_precision"),
                "version_id": h.get("version_id"),
            }
            for h in hops
        )

        chains.append({
            "start": hops[0]["subject"],
            "end": hops[-1]["object"],
            "relations": [h["relation"] for h in hops],
            "num_hops": len(hops),
            "hops": hops,
            "sources": sources,
            "severities": severities,
            "versions": versions,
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