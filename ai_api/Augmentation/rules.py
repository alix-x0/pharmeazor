"""
AI behavioral, safety, and grounding rules for Pharmeazor Augmentation & RAG.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from ai_api.Retrieval.base import SearchHit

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
    r"[àâäçéèêëîïôöùûüÿœæ]|\b(quel|quelle|quels|quelles|chez|dans|pour|avec|sans|posologie|médicament|est-ce|peut-on)\b",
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


def build_system_prompt(extra_rules: Optional[Sequence[str]] = None) -> str:
    """Build the full system prompt enforcing Pharmeazor's AI rules."""
    rules = list(PHARMEAZOR_SYSTEM_RULES)
    if extra_rules:
        rules.extend(rule.strip() for rule in extra_rules if rule and rule.strip())

    numbered_rules = "\n".join(f"{idx}. {rule}" for idx, rule in enumerate(rules, start=1))
    return f"{DEFAULT_SYSTEM_HEADER}\n\nMANDATORY RULES:\n{numbered_rules}"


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
    category = hit.section_category or md.get("section_category") or "other"

    content = (hit.content or "").strip()
    if max_chars is not None and max_chars > 0 and len(content) > max_chars:
        content = content[:max_chars].rstrip() + "..."

    header_line = f"Header: {hit.header}\n" if hit.header else ""
    return (
        f"[Source {index}] chunk_id={hit.chunk_id} | rank={hit.rank} | score={hit.score:.4f} | "
        f"brand={brand} | dci={dci} | source={source} | section={category}\n"
        f"{header_line}"
        f"Content:\n{content}"
    )


def format_kg_decision(decision: Mapping[str, Any]) -> str:
    """Format an inference_rules.apply_rules() decision into grounded KG context text."""
    if not decision:
        return ""
    if decision.get("abstained"):
        reason = decision.get("reason") or "insufficient_graph_evidence"
        return f"KNOWLEDGE GRAPH STATUS: ABSTAINED ({reason})."

    kept = decision.get("kept") or []
    conflicts = decision.get("conflicts") or []
    lines: List[str] = []

    if kept:
        lines.append("KNOWLEDGE GRAPH FACTS:")
        for idx, fact in enumerate(kept, start=1):
            src = fact.get("source_doc") or "Unknown"
            auth = fact.get("source_authority") or "Unknown"
            desc = f" | note={fact['description']}" if fact.get("description") else ""
            lines.append(
                f"- [KG {idx}] {fact.get('subject', '')} --{fact.get('relation', '')}--> "
                f"{fact.get('object', '')} (source={src}, authority={auth}{desc})"
            )

    if conflicts:
        lines.append("KNOWLEDGE GRAPH CONFLICTS DETECTED:")
        for conflict in conflicts:
            lines.append(
                f"- {conflict.get('subject', '')} {conflict.get('relation', '')}: "
                f"candidates={conflict.get('candidates', [])} ({conflict.get('reason', '')})"
            )

    return "\n".join(lines)


def format_context(
    hits: Sequence[SearchHit],
    max_chars_per_hit: Optional[int] = None,
    extra_context: Optional[str] = None,
) -> str:
    """Format retrieved SearchHit objects (and optional extra context) for the LLM."""
    parts: List[str] = []
    if hits:
        blocks = [
            format_hit_context(hit, index=idx, max_chars=max_chars_per_hit)
            for idx, hit in enumerate(hits, start=1)
        ]
        parts.append("\n\n---\n\n".join(blocks))
    else:
        parts.append("NO CONTEXT PASSAGES RETRIEVED.")

    if extra_context and extra_context.strip():
        parts.append(f"ADDITIONAL GROUNDED CONTEXT:\n{extra_context.strip()}")

    return "\n\n===\n\n".join(parts)


def build_rag_messages(
    question: str,
    hits: Sequence[SearchHit],
    extra_rules: Optional[Sequence[str]] = None,
    max_chars_per_hit: Optional[int] = None,
    extra_context: Optional[str] = None,
) -> List[Dict[str, str]]:
    """Build OpenAI-compatible chat messages combining AI rules, RAG context, and question."""
    clean_question = question.strip()
    if not clean_question:
        raise ValueError("Question cannot be empty.")

    system_prompt = build_system_prompt(extra_rules=extra_rules)
    context_block = format_context(
        hits,
        max_chars_per_hit=max_chars_per_hit,
        extra_context=extra_context,
    )

    user_prompt = (
        "CONTEXT PASSAGES:\n"
        f"{context_block}\n\n"
        "USER QUESTION:\n"
        f"{clean_question}\n\n"
        "INSTRUCTIONS:\n"
        "- Answer strictly using the CONTEXT PASSAGES above and follow all MANDATORY RULES.\n"
        "- Cite supporting passages inline as [Source N].\n"
        "- If the CONTEXT PASSAGES do not answer the question completely and safely, "
        "state clearly what cannot be answered from the provided documents."
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
