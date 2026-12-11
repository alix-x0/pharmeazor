from __future__ import annotations

import os
import re
import json
from typing import Any

try:
    from fastapi import APIRouter
except ImportError:  # pragma: no cover - optional when running orchestrator without FastAPI
    class APIRouter:  # type: ignore[no-redef]
        def __init__(self, *args, **kwargs):
            pass

        def post(self, *args, **kwargs):
            def _decorator(fn):
                return fn
            return _decorator
from pydantic import BaseModel

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional when python-dotenv is absent
    load_dotenv = None

try:
    from neo4j import GraphDatabase, READ_ACCESS
except ImportError:  # pragma: no cover - optional when running without Neo4j driver
    GraphDatabase = None  # type: ignore[assignment]
    READ_ACCESS = None  # type: ignore[assignment]

from ai_api.Augmentation.inference_rules import (
    apply_rules,
    collect_versions,
    format_conflict_notice,
)
from ai_api.Augmentation.rule_metrics import merge_counters
from ai_api.Augmentation.rules import (
    ABSTENTION_MARKER,
    apply_numeric_verification,
    audit_source_citations,
    detect_language,
    get_greeting_response,
    is_conversational_greeting,
    strip_source_citations,
)
from ai_api.Generation.llm_client import GroqOSSClient, LLMConfig
from ai_api.Tools.registry import detect_and_run_tools

if load_dotenv is not None:
    _api_dir = os.path.dirname(os.path.dirname(__file__))
    _root_dir = os.path.dirname(_api_dir)
    load_dotenv(os.path.join(_root_dir, ".env"))
    load_dotenv(os.path.join(_api_dir, ".env"), override=True)


router = APIRouter(prefix="/kg", tags=["kg-reasoning"])


ALLOWED_RELATIONS = [
    "CONTAINS_ACTIVE_INGREDIENT",
    "HAS_DOSAGE_FORM",
    "MANUFACTURED_BY",
    "HAS_ATC_CODE",
    "BELONGS_TO_CLASS",
    "IS_EQUIVALENT_TO",
    "TREATS",
    "CONTRAINDICATED_FOR",
    "INTERACTS_WITH",
    "HAS_ADVERSE_EFFECT",
    "REQUIRES_PRECAUTION_FOR",
    "HAS_MAX_DOSE",
    "HAS_POSOLOGY",
]


STOPWORDS = {
    "dans", "pour", "avec", "sans", "chez", "quel", "quelle", "quels", "quelles",
    "est", "sont", "une", "des", "les", "aux", "par", "sur", "que", "qui", "quoi",
    "peut", "doit", "combien", "comment", "what", "which", "when", "with", "from",
    "does", "the", "and", "for", "are", "is", "من", "في", "على", "ما", "هل",
    # Generic clinical-question words. Without these, ``_resolve_entities``
    # matches them as substrings of drug names (e.g. "sous" -> "… sous forme
    # de …"), creates false ambiguities and makes R6 abstain on valid
    # questions. Keep this list focused on words that are never drug names.
    "sous", "forme", "type", "patient", "patiente", "sujet", "homme", "femme",
    "nourrisson", "enfant", "adulte", "âgé", "âgée", "ans", "mois", "année",
    "années", "semaine", "semaines", "jour", "jours", "pendant", "depuis",
    "déjà", "veut", "prend", "prendre", "traité", "traitée", "traitement",
    "demande", "répondre", "donner", "recevoir", "doit-on", "peut-on",
    "est-il", "faut-il", "impose-t-il", "surveiller", "pourquoi", "risque",
    "dose", "prise", "prises", "maximum", "minimum", "modéré",
    "modérée", "intense", "sévère", "aigu", "aiguë", "chronique", "douleur",
    "fièvre", "insuffisance", "rénale", "hépatique", "asthmatique",
    "hypertendu", "hypertendue", "diabétique", "enceinte", "grossesse",
    "allaitement", "poids", "âge", "précaution", "précautions", "effet",
    "effets", "interaction", "interactions", "indication", "indications",
}

MAX_ENTITIES   = 10
MAX_SUBGRAPH   = 80
MAX_PATHS      = 40
MAX_FACTS_LLM  = 20

class QuestionRequest(BaseModel):
    question: str


def _open_driver():
    if GraphDatabase is None:
        raise RuntimeError("neo4j driver is not installed. Install ai_api/requirements.txt.")
    return GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        auth=(
            os.environ.get("NEO4J_USERNAME", "neo4j"),
            os.environ.get("NEO4J_PASSWORD", ""),
        ),
    )


def _open_read_session(driver):
    kwargs: dict[str, Any] = {"database": os.environ.get("NEO4J_DATABASE", "neo4j")}
    if READ_ACCESS is not None:
        kwargs["default_access_mode"] = READ_ACCESS
    return driver.session(**kwargs)


def _extract_keywords(question: str) -> list[str]:
    tokens = re.findall(
        r"[^\W\d_][^\W\d_]*(?:-[^\W\d_][^\W\d_]*)*",
        question.lower(),
        flags=re.UNICODE,
    )
    return [t for t in tokens if len(t) >= 4 and t not in STOPWORDS]


def _resolve_entities(driver, keywords: list[str]) -> list[dict]:
    if not keywords:
        return []

    query = """
    UNWIND $terms AS term
    MATCH (n)
    WHERE n.entity_type IN ['DRUG', 'ACTIVE_INGREDIENT', 'THERAPEUTIC_CLASS', 'ATC_CLASS']
      AND toLower(coalesce(n.name, '')) CONTAINS term
    WITH DISTINCT coalesce(n.id, n.name) AS id,
         coalesce(n.name, '')           AS name,
         n.entity_type                  AS entity_type,
         term                           AS matched_keyword
    ORDER BY CASE WHEN toLower(name) = term THEN 0 ELSE 1 END,
             size(name) ASC
    RETURN id, name, entity_type, matched_keyword
    LIMIT $limit
    """

    with _open_read_session(driver) as session:
        rows = session.execute_read(
            lambda tx: [dict(r) for r in tx.run(query, terms=keywords, limit=MAX_ENTITIES)]
        )

    # Prefer exact name matches per keyword so e.g. "doliprane" does not
    # trigger R6_abstain by pulling every dosage/combination variant.
    by_kw: dict[str, list[dict]] = {}
    for row in rows:
        kw = str(row.get("matched_keyword", "")).strip().casefold()
        by_kw.setdefault(kw, []).append(row)

    resolved: list[dict] = []
    for kw, group in by_kw.items():
        exact = [r for r in group if str(r.get("name", "")).strip().casefold() == kw]
        resolved.extend(exact if exact else group)
    return resolved




def _fetch_subgraph(driver, entity_ids: list[str]) -> tuple[list[dict], list[dict]]:

    if not entity_ids:
        return [], []

    neighborhood_query = """
    MATCH (start)
    WHERE (start.id IN $ids OR start.name IN $ids)
    MATCH (start)-[r1]->(mid)
    WHERE type(r1) IN $rels
    OPTIONAL MATCH (mid)-[r2]->(end)
    WHERE type(r2) IN $rels AND end <> start
    RETURN
      coalesce(start.name, start.id, '') AS start_name,
      coalesce(start.entity_type, '')    AS start_type,
      type(r1)          AS r1_type,
      properties(r1)    AS r1_props,
      coalesce(mid.name, mid.id, '')     AS mid_name,
      coalesce(mid.entity_type, '')      AS mid_type,
      type(r2)          AS r2_type,
      properties(r2)    AS r2_props,
      coalesce(end.name, end.id, '')     AS end_name,
      coalesce(end.entity_type, '')      AS end_type
    LIMIT $limit
    """

    hop_projection = """
        WITH relationships(p) AS rels, nodes(p) AS nds
        RETURN [i IN range(0, size(rels) - 1) | {
            subject:          coalesce(nds[i].name, nds[i].id, ''),
            subject_type:     coalesce(nds[i].entity_type, ''),
            relation:         type(rels[i]),
            object:           coalesce(nds[i + 1].name, nds[i + 1].id, ''),
            object_type:      coalesce(nds[i + 1].entity_type, ''),
            source_doc:       rels[i].source_doc,
            source_chunk_id:  rels[i].source_chunk_id,
            source_authority: rels[i].source_authority,
            description:      coalesce(rels[i].description, ''),
            severity:         rels[i].severity,
            confidence:       rels[i].confidence,
            collection_date:  rels[i].collection_date,
            collection_date_precision: rels[i].collection_date_precision,
            version_id:       rels[i].version_id
        }] AS hops
        LIMIT $path_limit
    """

    if len(entity_ids) >= 2:
        paths_query = f"""
        MATCH p = (start)-[r*1..4]-(end)
        WHERE (start.id IN $ids OR start.name IN $ids)
          AND (end.id IN $ids OR end.name IN $ids)
          AND start <> end
          AND all(rel IN relationships(p) WHERE type(rel) IN $rels)
          AND all(n IN nodes(p) WHERE size([x IN nodes(p) WHERE x = n]) = 1)
        {hop_projection}
        """
    else:
        paths_query = f"""
        MATCH p = (start)-[r*1..3]->(end)
        WHERE (start.id IN $ids OR start.name IN $ids)
          AND end <> start
          AND all(rel IN relationships(p) WHERE type(rel) IN $rels)
          AND all(n IN nodes(p) WHERE size([x IN nodes(p) WHERE x = n]) = 1)
        {hop_projection}
        """

    def _run_queries(tx):
        rows = tx.run(
            neighborhood_query,
            ids=entity_ids,
            rels=ALLOWED_RELATIONS,
            limit=MAX_SUBGRAPH,
        )
        path_rows = tx.run(
            paths_query,
            ids=entity_ids,
            rels=ALLOWED_RELATIONS,
            path_limit=MAX_PATHS,
        )
        return [dict(r) for r in rows], [dict(r) for r in path_rows]

    with _open_read_session(driver) as session:
        return session.execute_read(_run_queries)




def _build_prompt(
    question: str,
    decision: dict,
    tool_results: list[dict[str, Any]] | None = None,
) -> str:
    def _short(text: str, limit: int = 200) -> str:
        t = (text or "").strip()
        return t if len(t) <= limit else t[:limit].rstrip() + "..."

    compact_facts = [
        {
            "subject":          f["subject"],
            "relation":         f["relation"],
            "object":           f["object"],
            "description":      _short(f.get("description", "")),
            "source_doc":       f.get("source_doc"),
            "source_authority": f.get("source_authority"),
            "collection_date":  f.get("collection_date"),
            "severity":         f.get("severity"),
        }
        for f in decision["kept"][:MAX_FACTS_LLM]
    ]

    compact_chains = [
        {
            "start":             c.get("start"),
            "end":               c.get("end"),
            "num_hops":          c.get("num_hops"),
            "summary":           c.get("summary"),
            "sources":           c.get("sources", []),
            "severities":        c.get("severities", []),
            "weakest_authority": c.get("weakest_authority"),
            "hops": [
                {
                    "subject":          h.get("subject"),
                    "relation":         h.get("relation"),
                    "object":           h.get("object"),
                    "description":      _short(h.get("description", "")),
                    "source_doc":       h.get("source_doc"),
                    "source_authority": h.get("source_authority"),
                    "collection_date":  h.get("collection_date"),
                    "severity":         h.get("severity"),
                }
                for h in c.get("hops", [])
            ],
        }
        for c in decision.get("chains", [])[:5]
    ]
    chain_conflicts = decision.get("chain_conflicts", [])
    compact_tools = tool_results or []

    return f"""Question : {question}

FAITS AUTORISÉS — utilisé UNIQUEMENT ces faits, aucune connaissance externe :
{json.dumps(compact_facts, ensure_ascii=False)}

CHAÎNES MULTI-ÉTAPES :
{json.dumps(compact_chains, ensure_ascii=False)}

OUTILS EXÉCUTÉS (résultats déterministes / API — ne jamais inventer un résultat d'outil) :
{json.dumps(compact_tools, ensure_ascii=False)}

CONFLITS DÉTECTÉS :
{json.dumps(decision["conflicts"], ensure_ascii=False)}

CONFLITS DE CHAÎNES :
{json.dumps(chain_conflicts, ensure_ascii=False)}

ABSTENTION : {decision["abstained"]} ({decision["reason"] or "aucune"})

INSTRUCTIONS :
1. Réponds uniquement à partir des FAITS, des CHAÎNES MULTI-ÉTAPES et des OUTILS EXÉCUTÉS ci-dessus. Zéro connaissance médicale externe.
2. Préserve les conditions attachées à HAS_POSOLOGY / HAS_MAX_DOSE et le niveau de gravité des interactions. Si un outil a renvoyé une erreur ou `found=false`, signale-le honnêtement sans inventer de résultat.
3. Dans le champ `answer`, chaque phrase appuyée sur un fait doit se terminer par un marqueur `[SOURCE: <source_doc>]` reprenant exactement le champ `source_doc` du fait utilisé (ou `[SOURCE: tool:<name>]` si un outil a fourni le calcul/lookup). N'invente jamais de source.
4. Si un CONFLIT ou un CONFLIT DE CHAÎNES concerne la question, expose explicitement les deux valeurs, leurs sources et leurs dates de collecte, puis la règle P1–P5 qui tranche. Si `winner` vaut null, dis que le désaccord reste ouvert. Ne choisis jamais une valeur en silence.
5. Si ABSTENTION = true, refuse de répondre et explique pourquoi.
6. Réponds en JSON strict, sans texte autour :
   {{"answer": "... [SOURCE: dossier/fichier.json]", "sources": ["..."], "abstained": false}}
"""



def _call_llm(prompt: str, client: GroqOSSClient | None = None) -> str:
    llm = client or GroqOSSClient(LLMConfig.from_env(temperature=0.1))
    return llm.generate([{"role": "user", "content": prompt}]).content


def _parse_llm_output(raw: str, abstained_fallback: bool) -> dict:
    candidates = [raw]
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S | re.I)
    if fenced:
        candidates.insert(0, fenced.group(1))
    candidates.extend(match.group(0) for match in re.finditer(r"\{.*?\}", raw, re.S))

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return {"answer": raw, "sources": [], "abstained": abstained_fallback}




def _sources_footer(sources: list[str]) -> str:
    lines = "\n".join(f"- [SOURCE: {source}]" for source in sources)
    return f"Sources utilisées :\n{lines}"


def _enforce_citations(
    answer: str,
    sources: list[str],
    abstained: bool,
    *,
    repaired: bool = False,
) -> tuple[str, dict]:
    """Guarantee a citation on every non-abstention answer.

    - Abstentions keep no citation and carry an explicit marker.
    - Invalid paths are removed; valid ones are kept.
    - When no valid citation remains, a deterministic Sources block is appended
      from the graph sources only. No path is ever invented.
    """
    text = (answer or "").strip()
    if abstained:
        text = strip_source_citations(text)
        if ABSTENTION_MARKER not in text:
            text = f"{text}\n\n{ABSTENTION_MARKER}".strip()
        return text, {
            "cited": False,
            "citations": [],
            "valid": [],
            "invalid": [],
            "citation_count": 0,
            "repaired": False,
        }

    audit = audit_source_citations(text, sources)
    invalid = list(audit["invalid"])
    if invalid:
        text = strip_source_citations(text, keep=audit["valid"])
        repaired = True
        audit = audit_source_citations(text, sources)
    if not audit["cited"] and sources:
        text = f"{text.rstrip()}\n\n{_sources_footer(sources)}".strip()
        repaired = True
        audit = audit_source_citations(text, sources)
    audit["invalid"] = invalid + [
        value for value in audit["invalid"] if value not in invalid
    ]
    audit["repaired"] = repaired
    return text, audit


def _fmt_num(val: Any) -> str:
    if isinstance(val, (int, float)) and float(val).is_integer():
        return str(int(val))
    return str(val)


def _format_tool_evidence(trace: dict[str, Any]) -> str:
    """Build a unit-rich evidence string so numeric verification matches tool inputs/outputs."""
    parts = [json.dumps(trace, ensure_ascii=False)]
    result = trace.get("result")
    if isinstance(result, dict):
        if trace.get("name") == "renal_clearance":
            inputs = result.get("inputs") or {}
            crcl = _fmt_num(result.get("crcl_ml_min"))
            age = _fmt_num(inputs.get("age"))
            weight = _fmt_num(inputs.get("weight_kg"))
            creat = _fmt_num(inputs.get("creatinine_mg_dl"))
            parts.append(
                f"Cockcroft-Gault CrCl {crcl} mL/min | "
                f"{age} ans | {age} years | {weight} kg | "
                f"{creat} mg/dL | {creat} mg"
            )
    return " | ".join(parts)


async def ask_question(question: str) -> dict:
    if is_conversational_greeting(question):
        greeting_reply = get_greeting_response(question)
        return {
            "answer": greeting_reply,
            "raw_answer": greeting_reply,
            "prompt": "",
            "sources": [],
            "versions": [],
            "facts_used": [],
            "tools_used": [],
            "chains": [],
            "graph_path": [],
            "rules_applied": ["GREETING_BYPASS"],
            "rule_counters": {},
            "rule_stats": {},
            "conflicts": [],
            "chain_conflicts": [],
            "numeric_verification": {
                "answer": greeting_reply,
                "verified": True,
                "blocked": False,
                "unverified_claims": [],
                "matched_claims": [],
                "rule_counters": {},
                "rule_stats": {},
            },
            "citation_audit": {
                "cited": False,
                "citations": [],
                "valid": [],
                "invalid": [],
                "citation_count": 0,
                "repaired": False,
            },
            "abstained": False,
            "reason": "greeting",
            "entities_found": [],
            "keywords": [],
            "trace": {
                "num_entities": 0,
                "num_rows": 0,
                "num_paths": 0,
                "num_kept": 0,
                "num_dropped": 0,
                "num_chains": 0,
                "num_versions": 0,
                "num_conflicts": 0,
                "num_chain_conflicts": 0,
                "tools": [],
            },
        }

    driver = _open_driver()
    try:

        keywords = _extract_keywords(question)


        entities = _resolve_entities(driver, keywords)
        entity_ids = list(dict.fromkeys(e["id"] for e in entities))


        rows, paths = _fetch_subgraph(driver, entity_ids)


        decision = apply_rules(rows, entities, paths=paths)

        try:
            tool_traces = detect_and_run_tools(question)
        except Exception:
            tool_traces = []

        has_tool_success = any(
            isinstance(t, dict) and t.get("error") is None for t in tool_traces
        )
        if decision["abstained"] and has_tool_success:
            decision = {
                **decision,
                "abstained": False,
                "reason": None,
            }

        prompt = _build_prompt(question, decision, tool_results=tool_traces)


        raw_answer = _call_llm(prompt)


        parsed = _parse_llm_output(raw_answer, decision["abstained"])


        chains = decision.get("chains", [])
        chain_conflicts = decision.get("chain_conflicts", [])
        tool_sources = [
            f"tool:{t['name']}"
            for t in tool_traces
            if isinstance(t, dict) and t.get("error") is None and t.get("name")
        ]
        sources = sorted({
            *(
                f.get("source_doc")
                for f in decision["kept"]
                if f.get("source_doc")
            ),
            *(
                src
                for c in chains
                for src in c.get("sources", [])
                if src
            ),
            *tool_sources,
        })

        answer_text = parsed.get("answer", raw_answer)
        raw_answer_text = answer_text
        abstained = decision["abstained"] or parsed.get("abstained", False)
        citation_repaired = False

        # One retry when the model ignored the citation instruction. If it still
        # fails, the deterministic Sources block below provides a valid citation.
        if not abstained and sources:
            if not audit_source_citations(answer_text, sources)["cited"]:
                retry_prompt = (
                    prompt
                    + "\n\nRAPPEL FINAL : la réponse doit contenir au moins un "
                      "marqueur [SOURCE: <source_doc>] repris exactement des FAITS "
                      "AUTORISÉS. N'invente aucun chemin."
                )
                try:
                    retry_raw = _call_llm(retry_prompt)
                    retry_parsed = _parse_llm_output(retry_raw, False)
                    retry_answer = retry_parsed.get("answer", retry_raw)
                    retry_abstained = bool(retry_parsed.get("abstained", False))
                    if not retry_abstained and audit_source_citations(
                        retry_answer, sources
                    )["cited"]:
                        answer_text = retry_answer
                        citation_repaired = True
                except Exception:
                    # Keep the first answer; the Sources block will still cite it.
                    citation_repaired = False

        if not abstained and not sources:
            abstained = True
            decision["reason"] = decision.get("reason") or "no_sources_for_citation"

        evidence_items = list(decision["kept"]) + [
            hop for chain in chains for hop in chain.get("hops", [])
        ] + [
            {
                "description": _format_tool_evidence(t),
                "source_doc": f"tool:{t.get('name')}",
            }
            for t in tool_traces
            if isinstance(t, dict) and t.get("error") is None
        ]
        numeric_verification = (
            apply_numeric_verification(answer_text, evidence_items)
            if not abstained
            else {
                "answer": answer_text,
                "verified": True,
                "blocked": False,
                "unverified_claims": [],
                "matched_claims": [],
                "rule_counters": {},
                "rule_stats": {},
            }
        )
        answer_text = numeric_verification["answer"]
        conflicts = decision.get("conflicts", [])
        if conflicts and not abstained:
            notice = format_conflict_notice(conflicts, detect_language(question))
            if notice:
                answer_text = f"{answer_text.rstrip()}\n\n{notice}".strip()
        answer_text, citation_audit = _enforce_citations(
            answer_text,
            sources,
            abstained,
            repaired=citation_repaired,
        )

        versions = collect_versions(
            list(decision["kept"])
            + [hop for chain in chains for hop in chain.get("hops", [])]
        )
        graph_path = [
            [f["subject"], f["relation"], f["object"]]
            for f in decision["kept"]
        ]

        return {
            "answer":               answer_text,
            "raw_answer":           raw_answer_text,
            "prompt":               prompt,
            "sources":              sources,
            "versions":             versions,
            "facts_used":           decision["kept"],
            "tools_used":           tool_traces,
            "chains":               chains,
            "graph_path":           graph_path,
            "rules_applied":        decision["rules_applied"],
            "rule_counters":        merge_counters(
                decision.get("rule_counters", {}),
                numeric_verification.get("rule_counters", {}),
            ),
            "rule_stats":           {
                **decision.get("rule_stats", {}),
                **numeric_verification.get("rule_stats", {}),
            },
            "conflicts":            conflicts,
            "chain_conflicts":      chain_conflicts,
            "numeric_verification": numeric_verification,
            "citation_audit":       citation_audit,
            "abstained":            abstained,
            "reason":               decision["reason"],
            "entities_found":  entities,
            "keywords":        keywords,
            "trace": {
                "num_entities":        len(entities),
                "num_rows":            len(rows),
                "num_paths":           len(paths),
                "num_kept":            len(decision["kept"]),
                "num_dropped":         len(decision["dropped"]),
                "num_chains":          len(chains),
                "num_versions":        len(versions),
                "num_conflicts":       len(conflicts),
                "num_chain_conflicts": len(chain_conflicts),
                "tools":               tool_traces,
            },
        }
    finally:
        driver.close()




@router.post("/ask")
async def kg_ask(req: QuestionRequest):
    """
    POST /kg/ask
    Body: {"question": "..."}
    """
    return await ask_question(req.question)