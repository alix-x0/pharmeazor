"""
AI behavioral, safety, and grounding rules for Pharmeazor Augmentation & RAG.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from ai_api.Augmentation.inference_rules import (
    normalize_source_authority,
    resolve_value_conflict,
)
from ai_api.Augmentation.rule_metrics import new_counters, record
from ai_api.Retrieval.base import SearchHit
from ai_api.provenance import annotate_document_version, unique_versions

DEFAULT_SYSTEM_HEADER = (
    "You are Pharmeazor AI, a pharmaceutical information assistant grounded strictly in "
    "official medicine monographs and product documents (ANPP, Pharmnet DZ, BDPM, DailyMed)."
)

PHARMEAZOR_SYSTEM_RULES: tuple[str, ...] = (
    "STRICT GROUNDING ONLY: Answer using ONLY the facts explicitly stated in the retrieved "
    "CONTEXT PASSAGES below. Never use prior memory, assumptions, examples (such as unlisted "
    "risk factors or conversions), or unprovided external knowledge.",
    "ABSTAIN WHEN UNSUPPORTED: If the retrieved passages do not contain enough information to "
    "answer the question (or a required part of it such as exact dose, age/weight limit, "
    "contraindication, or interaction), DO NOT guess or fill in gaps. Explicitly state what is "
    "not available in the provided documents.",
    "NO DIAGNOSIS OR PRESCRIBING: Never diagnose a condition, prescribe a treatment, or give "
    "personalized medical advice. Recommend consulting a physician or pharmacist for clinical decisions.",
    "CITE PRODUCT, DCI, AND SOURCE: Identify the exact brand name, active ingredient (DCI), "
    "dosage/form, and document source when present in the context, and cite passages inline "
    "using [Source N] (and chunk_id when helpful).",
    "PRESERVE DIFFERENCES BETWEEN DOCUMENTS: Never merge or confuse different products, "
    "strengths, monotherapy vs. combination formulations, or regulatory sources. Highlight "
    "differences clearly if sources disagree.",
    "NUMERICAL AND SAFETY PRECISION: Reproduce dosages, weight/age thresholds, maximum daily "
    "doses, minimum dosing intervals, contraindications, and critical administration warnings "
    "exactly without rounding or omitting safety precautions.",
    "NO FABRICATED PRICES OR AVAILABILITY: Never invent medicine prices, reimbursement rates, "
    "pharmacy stock availability, or expiry dates unless explicitly stated in the retrieved passages.",
    "LANGUAGE MATCHING: Respond in the same language as the user's question while keeping "
    "product names, active ingredients, and cited facts exact.",
)

ABSTENTION_MESSAGES: Dict[str, str] = {
    "fr": (
        "Je ne dispose pas d'informations suffisantes dans les documents pharmaceutiques "
        "récupérés pour répondre de manière fiable à cette question. Veuillez vérifier le "
        "corpus ou consulter un médecin ou un pharmacien."
    ),
    "en": (
        "I do not have enough information in the retrieved pharmaceutical documents to "
        "answer this question reliably. Please verify the corpus or consult a doctor or pharmacist."
    ),
    "ar": (
        "لا تتوفر لدي معلومات كافية في الوثائق الدوائية المسترجعة للإجابة عن هذا السؤال "
        "بشكل موثوق. يُرجى التحقق من قاعدة البيانات أو استشارة طبيب أو صيدلي."
    ),
}

_ABSTENTION_MARKERS: tuple[str, ...] = (
    "do not have enough information",
    "don't have enough information",
    "not enough information in the retrieved",
    "not stated in the provided",
    "not mentioned in the provided",
    "not available in the provided",
    "not available in the retrieved",
    "does not contain",
    "do not contain",
    "does not mention",
    "no information on",
    "no information about",
    "cannot answer based on the provided",
    "insufficient information in the provided",
    "ne dispose pas d'informations suffisantes",
    "pas suffisamment d'informations",
    "ne contiennent pas suffisamment d'informations",
    "ne contient aucune information",
    "ne contiennent aucune information",
    "ne mentionne aucune information",
    "ne sont donc pas disponibles",
    "ne sont pas disponibles",
    "aucune information sur",
    "aucune information pertinente",
    "ne précise pas",
    "ne précise ni",
    "impossible de répondre à partir des documents",
    "لا تتوفر لدي معلومات كافية",
    "لا تحتوي الوثائق المسترجعة",
    "لا تتضمن أي معلومات",
)

_FRENCH_HINT_RE = re.compile(
    # Accented characters are a strong signal, but many clinical answers are
    # written without accents (``Dose maximale : 6000 mg par jour.``). The
    # function-word list below keeps those answers from being misclassified as
    # English, which would make the numeric rule emit an English block message.
    r"[àâäçéèêëîïôöùûüÿœæ]"
    r"|\b(quel|quelle|quels|quelles|chez|dans|pour|avec|sans|posologie|"
    r"médicament|medicament|est-ce|peut-on|par|jour|jours|"
    r"prise|traitement|adulte|enfant|maximale|quotidienne|recommandee|"
    r"recommandé|recommandée|doit|peut|sont|etre|être|cette|fois|pendant|"
    r"selon|apres|après|avant|contre|sous|les|des|une|est|ne|pas|que|qui|"
    r"sur|aux|du|au|le|la)\b",
    re.IGNORECASE,
)
_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")


def detect_language(text: str) -> str:
    """Detect whether text is Arabic ('ar'), French ('fr'), or English ('en')."""
    if _ARABIC_CHAR_RE.search(text):
        return "ar"
    if _FRENCH_HINT_RE.search(text):
        return "fr"
    return "en"


def get_abstention_message(question: str) -> str:
    """Return a deterministic abstention message matching the question's language."""
    lang = detect_language(question)
    return ABSTENTION_MESSAGES.get(lang, ABSTENTION_MESSAGES["en"])


def is_abstention_response(answer: str) -> bool:
    """Return True if an answer clearly indicates abstention due to missing evidence."""
    normalized = " ".join(answer.lower().split())
    return any(marker in normalized for marker in _ABSTENTION_MARKERS)


_GREETING_EXACT_EN: frozenset[str] = frozenset({
    "hi", "hii", "hiii", "hello", "helo", "hey", "heyy", "yo", "sup",
    "hi there", "hello there", "hey there",
    "good morning", "good afternoon", "good evening", "morning", "evening",
    "how are you", "how are u", "whats up", "what's up",
    "thanks", "thank you", "thx", "ty", "thank u",
    "ok", "okay", "bye", "goodbye", "see you", "good bye",
    "hi pharmeazor", "hello pharmeazor", "hey pharmeazor",
})

_GREETING_EXACT_FR: frozenset[str] = frozenset({
    "bonjour", "bonsoir", "salut", "slt", "coucou", "cc",
    "ca va", "ça va", "cv", "comment ca va", "comment ça va",
    "comment allez vous", "comment allez-vous",
    "merci", "merci beaucoup", "merci bien",
    "au revoir", "a bientot", "à bientôt", "bonne journee", "bonne journée",
    "bonne soiree", "bonne soirée", "daccord", "d'accord", "dac",
    "salam", "slm", "salam alaykoum", "salamou alaykoum", "marhaba", "ahlan",
    "labas", "bonjour pharmeazor", "salut pharmeazor",
})

_GREETING_EXACT_AR: frozenset[str] = frozenset({
    "مرحبا", "أهلا", "اهلا", "اهلين", "أهلين", "سلام",
    "السلام عليكم", "صباح الخير", "مساء الخير",
    "شكرا", "شكراً", "شكرا جزيلا", "كيف حالك", "لاباس",
    "مع السلامة", "حسنا", "نعم", "أهلا وسهلا",
})

GREETING_RESPONSES: Dict[str, str] = {
    "fr": (
        "Bonjour ! Je suis Pharmeazor AI, votre assistant d'information pharmaceutique. "
        "Posez-moi une question sur un médicament (posologie, contre-indications, interactions, "
        "effets indésirables ou adaptation rénale)."
    ),
    "en": (
        "Hello! I am Pharmeazor AI, your pharmaceutical information assistant. "
        "Feel free to ask a question about a medication (dosage, contraindications, "
        "interactions, adverse effects, or renal dose adjustment)."
    ),
    "ar": (
        "مرحباً! أنا Pharmeazor AI، مساعدك للمعلومات الصيدلانية. "
        "يمكنك طرح سؤال حول أي دواء (الجرعة، موانع الاستعمال، التداخلات الدوائية، "
        "الآثار الجانبية، أو تعديل الجرعة لمرضى الكلى)."
    ),
}


def _normalize_greeting_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s'\u0600-\u06FF-]", " ", (text or "").strip().lower())
    return " ".join(cleaned.split())


def is_conversational_greeting(text: str) -> bool:
    """Return True if *text* is a short conversational greeting/pleasantry with no clinical query."""
    norm = _normalize_greeting_text(text)
    if not norm or len(norm.split()) > 5:
        return False
    if norm in _GREETING_EXACT_EN or norm in _GREETING_EXACT_FR or norm in _GREETING_EXACT_AR:
        return True
    # Handle combinations like "bonjour merci", "hi how are you", "salut ca va"
    tokens = norm.split()
    single_word_pool = {
        "hi", "hello", "hey", "bonjour", "bonsoir", "salut", "coucou",
        "salam", "marhaba", "ahlan", "thanks", "thank", "you", "merci",
        "ok", "okay", "bye", "ca", "ça", "va", "cv", "labas",
    }
    return len(tokens) <= 3 and all(tok in single_word_pool for tok in tokens)


def get_greeting_response(text: str) -> str:
    """Return a polite conversational greeting reply without any drug citations."""
    norm = _normalize_greeting_text(text)
    if _ARABIC_CHAR_RE.search(text or "") or norm in _GREETING_EXACT_AR:
        return GREETING_RESPONSES["ar"]
    if norm in _GREETING_EXACT_FR or detect_language(text or "") == "fr":
        return GREETING_RESPONSES["fr"]
    return GREETING_RESPONSES["en"]


SOURCE_CITATION_RE = re.compile(r"\[\s*SOURCE:\s*([^\]]+?)\s*\]", re.IGNORECASE)
ABSTENTION_MARKER = "[ABSTENTION: insufficient evidence]"
_CITATION_INDEX_RE = re.compile(r"\[Source\s+(\d+)\]", re.IGNORECASE)


def _normalize_source_path(value: str) -> str:
    return str(value or "").strip().replace("\\", "/").casefold()


def _source_matches(citation: str, known_sources: Sequence[str]) -> bool:
    """Return True when a cited path matches one of the sources actually used."""
    cited = _normalize_source_path(citation)
    if not cited:
        return False
    for source in known_sources:
        known = _normalize_source_path(source)
        if not known:
            continue
        if cited == known or cited.endswith("/" + known) or known.endswith("/" + cited):
            return True
    return False


def audit_source_citations(answer: str, known_sources: Sequence[str]) -> Dict[str, Any]:
    """Audit ``[SOURCE: dossier/file]`` markers against the evidence actually used."""
    citations = [match.strip() for match in SOURCE_CITATION_RE.findall(answer or "")]
    valid = [citation for citation in citations if _source_matches(citation, known_sources)]
    invalid = [citation for citation in citations if not _source_matches(citation, known_sources)]
    return {
        "cited": bool(valid),
        "citations": citations,
        "valid": valid,
        "invalid": invalid,
        "citation_count": len(citations),
    }


def strip_source_citations(
    answer: str,
    keep: Optional[Sequence[str]] = None,
) -> str:
    """Remove ``[SOURCE: ...]`` markers, optionally keeping the valid ones."""

    def _replace(match: re.Match[str]) -> str:
        path = match.group(1).strip()
        if keep is None:
            return ""
        return match.group(0) if _source_matches(path, keep) else ""

    cleaned = SOURCE_CITATION_RE.sub(_replace, answer or "")
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def audit_numeric_citations(answer: str, hit_count: int) -> Dict[str, Any]:
    """Audit RAG ``[Source N]`` markers against the number of retrieved passages."""
    indices = [int(value) for value in _CITATION_INDEX_RE.findall(answer or "")]
    valid = [index for index in indices if 1 <= index <= hit_count]
    invalid = [index for index in indices if not 1 <= index <= hit_count]
    return {
        "cited": bool(valid),
        "citations": [str(index) for index in indices],
        "valid": [str(index) for index in valid],
        "invalid": [str(index) for index in invalid],
        "citation_count": len(indices),
    }


def build_system_prompt(extra_rules: Optional[Sequence[str]] = None) -> str:
    """Build the full system prompt enforcing Pharmeazor's AI rules."""
    rules = list(PHARMEAZOR_SYSTEM_RULES)
    if extra_rules:
        rules.extend(rule.strip() for rule in extra_rules if rule and rule.strip())

    numbered_rules = "\n".join(f"{idx}. {rule}" for idx, rule in enumerate(rules, start=1))
    return f"{DEFAULT_SYSTEM_HEADER}\n\nMANDATORY RULES:\n{numbered_rules}"


_CITATION_MARKER_RE = re.compile(r"\[Source\s+\d+\]", re.IGNORECASE)
_NUMERIC_CLAIM_RE = re.compile(
    r"(?<![A-Za-zÀ-ÿ0-9_])"
    r"(\d+(?:[.,]\d+)?)"
    r"(?:\s*(%|mg|g|µg|mcg|kg|ml|l|ui|h|heures?|j|jours?|ans?|mois|semaines?)(?:/(?:j|jour|kg|h))?)?"
    r"(?![A-Za-zÀ-ÿ0-9_])",
    re.IGNORECASE,
)


def _normalize_numeric_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(",", ".").lower()).strip()


def _extract_numeric_claims(text: str) -> List[str]:
    """Extract numeric values (with optional units) while ignoring [Source N] and [SOURCE: ...] citations."""
    cleaned = _CITATION_MARKER_RE.sub(" ", text or "")
    cleaned = SOURCE_CITATION_RE.sub(" ", cleaned)
    claims: List[str] = []
    seen: set[str] = set()
    for match in _NUMERIC_CLAIM_RE.finditer(cleaned):
        raw = " ".join(match.group(0).split())
        key = _normalize_numeric_text(raw)
        if key and key not in seen:
            seen.add(key)
            claims.append(raw)
    return claims


def _evidence_to_texts(evidence: Sequence[Any]) -> List[str]:
    texts: List[str] = []
    for item in evidence:
        if isinstance(item, str):
            texts.append(item)
        elif isinstance(item, SearchHit):
            texts.append(item.content or "")
            if item.header:
                texts.append(item.header)
            source_doc = (item.metadata or {}).get("source_doc")
            if isinstance(source_doc, str) and source_doc.strip():
                texts.append(source_doc)
        elif isinstance(item, dict):
            for field in ("content", "description", "object", "subject", "summary", "source_doc"):
                val = item.get(field)
                if isinstance(val, str) and val.strip():
                    texts.append(val)
    return texts


def verify_numeric_claims(answer: str, evidence: Sequence[Any]) -> Dict[str, Any]:
    """
    Deterministically verify that every numeric claim in `answer` appears verbatim
    (modulo whitespace and decimal comma/dot) in the provided evidence passages.
    """
    claims = _extract_numeric_claims(answer)
    if not claims:
        return {
            "verified": True,
            "claims": [],
            "matched": [],
            "unverified": [],
        }

    evidence_texts = _evidence_to_texts(evidence)
    combined_raw = "\n".join(evidence_texts).lower()
    combined_norm = _normalize_numeric_text(combined_raw)
    combined_compact = combined_norm.replace(" ", "")

    matched: List[str] = []
    unverified: List[str] = []

    for claim in claims:
        claim_lower = " ".join(claim.lower().split())
        claim_norm = _normalize_numeric_text(claim)
        claim_compact = claim_norm.replace(" ", "")

        if (
            claim_lower in combined_raw
            or claim_norm in combined_norm
            or claim_compact in combined_compact
        ):
            matched.append(claim)
        else:
            unverified.append(claim)

    return {
        "verified": len(unverified) == 0,
        "claims": claims,
        "matched": matched,
        "unverified": unverified,
    }


def apply_numeric_verification(
    answer: str,
    evidence: Sequence[Any],
    *,
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Block and flag any answer containing numeric claims absent from the cited evidence.
    """
    check = verify_numeric_claims(answer, evidence)
    counters = new_counters()
    record(counters, "NUMERIC_VERIFY")
    rule_stats = {
        "NUMERIC_VERIFY": {
            "claims": len(check["claims"]),
            "unverified": len(check["unverified"]),
            "blocked": 0,
        }
    }
    if check["verified"]:
        return {
            "answer": answer,
            "verified": True,
            "blocked": False,
            "unverified_claims": [],
            "matched_claims": check["matched"],
            "rule_counters": counters,
            "rule_stats": rule_stats,
        }

    lang = language or detect_language(answer)
    rule_stats["NUMERIC_VERIFY"]["blocked"] = 1
    flagged = ", ".join(check["unverified"])
    if lang == "fr":
        blocked_answer = (
            "Vérification numérique échouée : les valeurs suivantes ne figurent pas "
            f"dans les passages cités et ont été bloquées ({flagged}). "
            "Veuillez consulter directement la notice officielle."
        )
    elif lang == "ar":
        blocked_answer = (
            "فشل التحقق الرقمي: القيم التالية غير موجودة في المقاطع المستشهد بها "
            f"وقد تم حجبها ({flagged}). يُرجى مراجعة النشرة الرسمية مباشرة."
        )
    else:
        blocked_answer = (
            "Numeric verification failed: the following values were not found in the "
            f"cited passages and have been blocked ({flagged}). "
            "Please consult the official monograph directly."
        )

    return {
        "answer": blocked_answer,
        "original_answer": answer,
        "verified": False,
        "blocked": True,
        "unverified_claims": check["unverified"],
        "matched_claims": check["matched"],
        "rule_counters": counters,
        "rule_stats": rule_stats,
    }


def _rag_claim(hit: SearchHit, auth_info: Dict[str, Any], value: str) -> Dict[str, Any]:
    """Build one P1–P5 conflict claim from a retrieval hit."""
    md = hit.metadata or {}
    return {
        "value": value,
        "source": md.get("source_doc") or auth_info["source"],
        "source_doc": md.get("source_doc"),
        "source_authority": auth_info["authority"],
        "collection_date": md.get("collection_date"),
        "authority_rank": auth_info["rank"],
        "confidence": md.get("confidence"),
        "score": hit.score,
        "version_id": md.get("version_id"),
        "chunk_id": hit.chunk_id,
    }


def apply_rag_hit_rules(hits: Sequence[SearchHit]) -> Dict[str, Any]:
    """
    Rank retrieved SearchHits by source authority (CDC §3), filter out unofficial
    sources, annotate each hit with its document version key, and resolve
    cross-source numeric disagreements through policies P1–P5.
    """
    rules_applied: List[str] = []
    counters = new_counters()
    rule_stats: Dict[str, Dict[str, Any]] = {}
    ranked_entries: List[tuple[tuple[int, int, float], SearchHit, Dict[str, Any]]] = []
    dropped_hits: List[SearchHit] = []

    for hit in hits:
        if not isinstance(hit.metadata, dict):
            hit.metadata = {}
        # Version keys are derived on read; the corpus itself is untouched.
        annotate_document_version(hit.content or "", hit.metadata)
        md = hit.metadata
        raw_source = md.get("source") or "Unknown"
        auth_input = md.get("source_authority") or raw_source
        rank, auth_label = normalize_source_authority(auth_input)

        if rank >= 5 and auth_label == "NON_OFFICIEL":
            dropped_hits.append(hit)
            continue

        info = {
            "rank": rank,
            "authority": auth_label,
            "source": str(raw_source),
        }
        ranked_entries.append(((rank, hit.rank, -hit.score), hit, info))

    ranked_entries.sort(key=lambda item: item[0])
    ranked_hits = [item[1] for item in ranked_entries]
    hit_authorities = {item[1].chunk_id: item[2] for item in ranked_entries}
    versions = unique_versions(
        {
            "source_doc": (hit.metadata or {}).get("source_doc"),
            "collection_date": (hit.metadata or {}).get("collection_date"),
            "precision": (hit.metadata or {}).get("collection_date_precision"),
            "version_id": (hit.metadata or {}).get("version_id"),
        }
        for hit in ranked_hits
    )

    rules_applied.append(
        f"RAG_R1_authority: kept {len(ranked_hits)} hit(s), dropped {len(dropped_hits)} unofficial hit(s)"
    )
    record(counters, "RAG_R1_authority")
    rule_stats["RAG_R1_authority"] = {
        "kept": len(ranked_hits),
        "dropped": len(dropped_hits),
    }

    # Cross-source conflict detection on numeric values per (product, section)
    grouped: Dict[tuple[str, str], List[tuple[SearchHit, Dict[str, Any], List[str]]]] = {}
    for hit in ranked_hits:
        md = hit.metadata or {}
        product = str(md.get("dci") or md.get("brand") or "").strip()
        if not product:
            continue
        section = str(hit.section_category or md.get("section_category") or "other").strip().lower()
        claims = [_normalize_numeric_text(c) for c in _extract_numeric_claims(hit.content or "")]
        if not claims:
            continue
        grouped.setdefault((product.casefold(), section), []).append(
            (hit, hit_authorities[hit.chunk_id], claims)
        )

    conflicts: List[Dict[str, Any]] = []
    for (_, section), items in grouped.items():
        by_source: Dict[str, Dict[str, Any]] = {}
        all_values: set[str] = set()
        group_claims: List[Dict[str, Any]] = []
        for hit, auth_info, claims in items:
            src_key = auth_info["source"].strip().casefold()
            entry = by_source.setdefault(
                src_key,
                {
                    "source": auth_info["source"],
                    "authority": auth_info["authority"],
                    "rank": auth_info["rank"],
                    "chunk_id": hit.chunk_id,
                    "values": set(),
                },
            )
            entry["values"].update(claims)
            all_values.update(claims)
            group_claims.extend(_rag_claim(hit, auth_info, claim) for claim in claims)

        if len(by_source) > 1:
            value_sets = {frozenset(v["values"]) for v in by_source.values()}
            if len(value_sets) > 1:
                resolution = resolve_value_conflict(group_claims)
                if resolution is None:
                    continue
                sorted_sources = sorted(by_source.values(), key=lambda s: s["rank"])
                preferred = sorted_sources[0]
                first_md = items[0][0].metadata or {}
                product_label = str(first_md.get("dci") or first_md.get("brand") or "")
                conflicts.append({
                    "product": product_label,
                    "section": section,
                    "values": sorted(all_values),
                    "value_a": resolution["value_a"],
                    "value_b": resolution["value_b"],
                    "sources": resolution["sources"],
                    "dates": resolution["dates"],
                    "winner": resolution["winner"],
                    "rule": resolution["rule"],
                    "policy": resolution["policy"],
                    "sources_detail": [
                        {
                            "source": s["source"],
                            "authority": s["authority"],
                            "rank": s["rank"],
                            "chunk_id": s["chunk_id"],
                            "values": sorted(s["values"]),
                        }
                        for s in sorted_sources
                    ],
                    "preferred_source": preferred["source"],
                    "preferred_authority": preferred["authority"],
                    "reason": (
                        f"Cross-source disagreement in '{section}' for '{product_label}': "
                        f"'{resolution['value_a']}' vs '{resolution['value_b']}'. "
                        f"{resolution['reason']}"
                    ),
                })

    rules_applied.append(
        f"RAG_R2_conflicts: detected {len(conflicts)} cross-source conflict(s)"
    )
    record(counters, "RAG_R2_conflicts")
    rule_stats["RAG_R2_conflicts"] = {"conflicts": len(conflicts)}

    abstained = len(ranked_hits) == 0
    reason = "no_authoritative_hits" if abstained else None
    if abstained:
        record(counters, "RAG_R3_abstain_no_authoritative_hit")
        rule_stats["RAG_R3_abstain_no_authoritative_hit"] = {"kept": 0}
        rules_applied.append("RAG_R3_abstain: no authoritative hits available")

    return {
        "ranked_hits": ranked_hits,
        "dropped_hits": dropped_hits,
        "hit_authorities": hit_authorities,
        "versions": versions,
        "conflicts": conflicts,
        "abstained": abstained,
        "reason": reason,
        "rules_applied": rules_applied,
        "rule_counters": counters,
        "rule_stats": rule_stats,
    }


def format_hit_context(
    hit: SearchHit,
    index: int,
    max_chars: Optional[int] = None,
) -> str:
    """Format a single SearchHit into an attributed context block for the LLM."""
    md = hit.metadata or {}
    brand = md.get("brand") or "Unknown"
    dci = md.get("dci") or "Unknown"
    source = md.get("source") or "Unknown"
    auth_rank, auth_label = normalize_source_authority(md.get("source_authority") or source)
    category = hit.section_category or md.get("section_category") or "other"

    content = (hit.content or "").strip()
    if max_chars is not None and max_chars > 0 and len(content) > max_chars:
        content = content[:max_chars].rstrip() + "..."

    header_line = f"Header: {hit.header}\n" if hit.header else ""
    provenance = []
    if md.get("collection_date"):
        provenance.append(f"collection_date={md['collection_date']}")
    if md.get("version_id"):
        provenance.append(f"version_id={md['version_id']}")
    provenance_line = f" | {' | '.join(provenance)}" if provenance else ""
    return (
        f"[Source {index}] chunk_id={hit.chunk_id} | rank={hit.rank} | score={hit.score:.4f} | "
        f"brand={brand} | dci={dci} | source={source} | authority={auth_label} (rank={auth_rank}) | "
        f"section={category}{provenance_line}\n"
        f"{header_line}"
        f"Content:\n{content}"
    )


def format_context(
    hits: Sequence[SearchHit],
    max_chars_per_hit: Optional[int] = None,
) -> str:
    """Format retrieved SearchHit objects into a numbered context block."""
    if not hits:
        return "NO CONTEXT PASSAGES RETRIEVED."
    blocks = [
        format_hit_context(hit, index=idx, max_chars=max_chars_per_hit)
        for idx, hit in enumerate(hits, start=1)
    ]
    return "\n\n---\n\n".join(blocks)


def build_rag_messages(
    question: str,
    hits: Sequence[SearchHit],
    extra_rules: Optional[Sequence[str]] = None,
    max_chars_per_hit: Optional[int] = None,
    hit_decision: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """Build OpenAI-compatible chat messages combining AI rules, RAG context, and question."""
    clean_question = question.strip()
    if not clean_question:
        raise ValueError("Question cannot be empty.")

    decision = hit_decision if hit_decision is not None else (
        apply_rag_hit_rules(hits) if hits else {"ranked_hits": [], "conflicts": []}
    )
    ordered_hits = decision.get("ranked_hits", list(hits))
    conflicts = decision.get("conflicts", [])

    system_prompt = build_system_prompt(extra_rules=extra_rules)
    context_block = format_context(ordered_hits, max_chars_per_hit=max_chars_per_hit)

    conflict_block = ""
    if conflicts:
        lines = [
            f"- {c['reason']}"
            for c in conflicts
        ]
        conflict_block = (
            "\n\nSOURCE AUTHORITY & CONFLICTS:\n"
            + "\n".join(lines)
            + "\nFor every conflict, state both values, their sources and collection dates, "
              "and explain why the winner wins under policies P1–P5. If winner is null "
              "(P5_UNRESOLVED), say explicitly that the disagreement remains open. "
              "Never silently pick one value."
        )

    user_prompt = (
        "CONTEXT PASSAGES:\n"
        f"{context_block}"
        f"{conflict_block}\n\n"
        "USER QUESTION:\n"
        f"{clean_question}\n\n"
        "INSTRUCTIONS:\n"
        "- Answer strictly using the CONTEXT PASSAGES above and follow all MANDATORY RULES.\n"
        "- Cite supporting passages inline as [Source N] and respect source authority ranking.\n"
        "- If the CONTEXT PASSAGES do not answer the question completely and safely, "
        "state clearly what cannot be answered from the provided documents."
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]