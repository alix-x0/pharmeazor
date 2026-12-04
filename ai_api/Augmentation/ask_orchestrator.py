from __future__ import annotations

import os
import re
import json
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from neo4j import GraphDatabase
from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

from ai_api.Augmentation.inference_rules import apply_rules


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
}

MAX_ENTITIES   = 10
MAX_SUBGRAPH   = 80
MAX_FACTS_LLM  = 40

class QuestionRequest(BaseModel):
    question: str


load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))


def _open_driver():
    return GraphDatabase.driver(
        os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        auth=(
            os.environ.get("NEO4J_USERNAME", "neo4j"),
            os.environ.get("NEO4J_PASSWORD", ""),
        ),
    )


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
    MATCH (n)
    WHERE n.entity_type IN ['DRUG','ACTIVE_INGREDIENT']
      AND any(t IN $terms WHERE toLower(coalesce(n.name,'')) CONTAINS t)
    RETURN coalesce(n.id, n.name) AS id,
           coalesce(n.name, '')   AS name,
           n.entity_type          AS entity_type
    LIMIT $limit
    """

    with driver.session(database=os.environ["NEO4J_DATABASE"]) as session:
        rows = session.run(query, terms=keywords, limit=MAX_ENTITIES)
        return [dict(r) for r in rows]




def _fetch_subgraph(driver, entity_ids: list[str]) -> list[dict]:

    if not entity_ids:
        return []

    query = """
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

    with driver.session(database=os.environ["NEO4J_DATABASE"]) as session:
        rows = session.run(
            query,
            ids=entity_ids,
            rels=ALLOWED_RELATIONS,
            limit=MAX_SUBGRAPH,
        )
        return [dict(r) for r in rows]




def _build_prompt(question: str, decision: dict) -> str:


    compact_facts = [
        {
            "subject":          f["subject"],
            "relation":         f["relation"],
            "object":           f["object"],
            "description":      f.get("description", ""),
            "source_doc":       f.get("source_doc"),
            "source_authority": f.get("source_authority"),
            "severity":         f.get("severity"),
        }
        for f in decision["kept"]
    ]

    return f"""Question : {question}

FAITS AUTORISÉS — utilisé UNIQUEMENT ces faits, aucune connaissance externe :
{json.dumps(compact_facts, ensure_ascii=False, indent=2)}

CONFLITS DÉTECTÉS :
{json.dumps(decision["conflicts"], ensure_ascii=False, indent=2)}

ABSTENTION : {decision["abstained"]} ({decision["reason"] or "aucune"})

INSTRUCTIONS :
1. Réponds uniquement à partir des FAITS ci-dessus. Zéro connaissance médicale externe.
2. Préserve les conditions attachées à HAS_POSOLOGY / HAS_MAX_DOSE.
3. Pour chaque affirmation, cite [SOURCE: <source_doc>].
4. Si un CONFLIT concerne la question, signale-le explicitement.
5. Si ABSTENTION = true, refuse de répondre et explique pourquoi.
6. Réponds en JSON strict, sans texte autour :
   {{"answer": "...", "sources": ["..."], "abstained": false}}
"""



def _call_llm(prompt: str) -> str:
    api_key = os.environ.get("GROQ_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("No GROQ_API_KEY or OPENAI_API_KEY is configured")

    base_url = os.environ.get("GROQ_BASE_URL")
    if base_url:
        client_kwargs = {"api_key": api_key, "base_url": base_url}
        model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    else:
        client_kwargs = {"api_key": api_key}
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    with OpenAI(timeout=30.0, **client_kwargs) as client:
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
            )
        except OpenAIError as exc:
            raise RuntimeError("The augmentation LLM request failed") from exc

    content = response.choices[0].message.content if response.choices else None
    if not content:
        raise RuntimeError("The augmentation LLM returned an empty answer")
    return content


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




async def ask_question(question: str) -> dict:

    driver = _open_driver()
    try:

        keywords = _extract_keywords(question)


        entities = _resolve_entities(driver, keywords)
        entity_ids = [e["id"] for e in entities]


        rows = _fetch_subgraph(driver, entity_ids)


        decision = apply_rules(rows, entities)


        prompt = _build_prompt(question, decision)


        raw_answer = _call_llm(prompt)


        parsed = _parse_llm_output(raw_answer, decision["abstained"])


        sources = sorted({
            f.get("source_doc")
            for f in decision["kept"]
            if f.get("source_doc")
        })


        graph_path = [
            [f["subject"], f["relation"], f["object"]]
            for f in decision["kept"]
        ]

        return {
            "answer":         parsed.get("answer", raw_answer),
            "sources":        sources,
            "facts_used":     decision["kept"],
            "graph_path":     graph_path,
            "rules_applied":  decision["rules_applied"],
            "conflicts":      decision["conflicts"],
            "abstained":      decision["abstained"] or parsed.get("abstained", False),
            "reason":         decision["reason"],
            "entities_found": entities,
            "keywords":       keywords,
            "trace": {
                "num_entities":  len(entities),
                "num_rows":      len(rows),
                "num_kept":      len(decision["kept"]),
                "num_dropped":   len(decision["dropped"]),
                "num_conflicts": len(decision["conflicts"]),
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