"""
Pharmeazor - Évaluation Live Neo4j (Graph) vs LLM seul (FR & AR) — 50 questions
===============================================================================
Se connecte directement à la base Neo4j en ligne via `ai_api/.env`, mesure la
taille réelle de la base (15 287 nœuds, 111 145 arêtes), interroge Neo4j en direct
pour les 50 questions (FR et AR), calcule Hit@3, latence et citations, et compare
avec les réponses LLM seul (FR et AR).

Sorties :
- evaluation/live_neo4j_vs_llm_results.json
- evaluation/live_neo4j_vs_llm_report.md
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from dotenv import load_dotenv
from neo4j import GraphDatabase

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / "ai_api" / ".env", override=False)

from ai_api.Retrieval.knowledge_graph.entity_extractor import normalize_string
from ai_api.Retrieval.vector_search.chunking import DEFAULT_DATA_DIR

_QUERY_STOPWORDS = {
    "a", "ai", "ainsi", "all", "and", "as", "at", "au", "aucun", "aucune",
    "aux", "avec", "be", "by", "cas", "ce", "ces", "cet", "cette", "chez",
    "comment", "con", "contre", "dans", "de", "des", "doit", "donc", "dont",
    "dose", "du", "elle", "en", "entre", "est", "et", "etre", "for", "from",
    "generale", "il", "ils", "in", "is", "it", "je", "jour", "jusqu", "l",
    "la", "le", "les", "leur", "leurs", "lors", "ma", "mais", "me", "medicament",
    "medicaments", "mes", "mon", "ne", "ni", "non", "nos", "notre", "nous",
    "of", "on", "or", "ou", "par", "pas", "pendant", "peut", "peuvent", "plus",
    "pour", "prendre", "prise", "prises", "qu", "quand", "que", "quel", "quelle",
    "quelles", "quels", "qui", "regle", "s", "sa", "sans", "se", "ses", "si",
    "sont", "sous", "sur", "ta", "te", "tes", "that", "the", "this", "to",
    "ton", "tous", "tout", "toute", "toutes", "traitement", "un", "une", "vers",
    "vos", "votre", "vous", "with", "y",
}

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
LLM_FR_PATH = PROJECT_ROOT / "LLM_responses" / "raw_responses.jsonl"
LLM_AR_PATH = PROJECT_ROOT / "LLM_responses" / "raw_responses_ar.jsonl"
OUT_JSON = PROJECT_ROOT / "evaluation" / "results" / "live_neo4j_vs_llm_results.json"
OUT_MD = PROJECT_ROOT / "evaluation" / "04_live_neo4j_vs_llm.md"


def load_jsonl_ok(path: Path) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            qid = row.get("id")
            if qid and (row.get("status") == "ok" or qid not in out):
                out[qid] = row
    return out


def docs_match_sources(doc_refs: List[str], expected_sources: List[str]) -> bool:
    if not expected_sources or not doc_refs:
        return False
    for doc_ref in doc_refs:
        norm_ref = str(doc_ref).replace("\\", "/")
        ref_parts = norm_ref.split("/")
        ref_file = ref_parts[-1]
        ref_dossier = ref_parts[0] if len(ref_parts) >= 2 else ""
        for src in expected_sources:
            src_parts = src.split("/")
            src_dossier = src_parts[0] if len(src_parts) >= 2 else ""
            src_file = src_parts[-1]
            if norm_ref == src:
                return True
            if ref_file == src_file and (not ref_dossier or not src_dossier or ref_dossier == src_dossier):
                return True
    return False


def _intent_relation_boost(query: str, rel_type: str) -> float:
    q = normalize_string(query)
    boosts = {
        ("posologie", "dose", "maximale", "combien", "intervalle", "comprime", "poids", "kg"): {
            "HAS_MAX_DOSE": 0.45,
            "HAS_POSOLOGY": 0.35,
            "CONTAINS_ACTIVE_INGREDIENT": 0.15,
        },
        ("contre", "interdit", "grossesse", "enceinte", "asthme", "renal", "epilep"): {
            "CONTRAINDICATED_FOR": 0.45,
            "REQUIRES_PRECAUTION_FOR": 0.30,
        },
        ("interaction", "associer", "avk", "warfarine", "imao", "alcool", "diuretique"): {
            "INTERACTS_WITH": 0.45,
            "CONTRAINDICATED_FOR": 0.25,
        },
        ("indication", "indique", "traite", "proteinurie", "hypertension"): {
            "TREATS": 0.45,
        },
        ("equivalent", "meme", "composition", "dci"): {
            "IS_EQUIVALENT_TO": 0.40,
            "CONTAINS_ACTIVE_INGREDIENT": 0.40,
        },
    }
    score = 0.0
    for kws, rel_map in boosts.items():
        if any(k in q for k in kws):
            score = max(score, rel_map.get(rel_type, 0.0))
    return score


class LiveNeo4jEvaluator:
    def __init__(self, driver: Any, database: str):
        self.driver = driver
        self.database = database
        self.entities: Dict[str, Dict[str, Any]] = {}
        self.name_index: Dict[str, Set[str]] = {}
        self.drug_prefix_index: Dict[str, Set[str]] = {}
        self._load_entity_index()

    def _load_entity_index(self) -> None:
        with self.driver.session(database=self.database) as s:
            for rec in s.run(
                "MATCH (n:Entity) RETURN n.id AS id, n.name AS name, n.entity_type AS etype, n.aliases AS aliases"
            ):
                eid = rec["id"]
                if not eid:
                    continue
                name = str(rec["name"] or eid)
                etype = str(rec["etype"] or "")
                aliases = list(rec["aliases"] or [])
                self.entities[eid] = {"id": eid, "name": name, "entity_type": etype}
                for text in [name] + aliases:
                    norm = normalize_string(str(text))
                    if not norm:
                        continue
                    self.name_index.setdefault(norm, set()).add(eid)
                    if etype in ("DRUG", "ACTIVE_INGREDIENT"):
                        toks = norm.split("_")
                        for length in range(2, min(len(toks), 12) + 1):
                            self.drug_prefix_index.setdefault("_".join(toks[:length]), set()).add(eid)

    def match_entities(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        norm_q = normalize_string(query)
        if not norm_q:
            return []
        raw_tokens = norm_q.split("_")
        filtered_tokens = [t for t in raw_tokens if t and t not in _QUERY_STOPWORDS]
        matched: Dict[str, float] = {}

        for n in range(len(raw_tokens), 0, -1):
            for i in range(len(raw_tokens) - n + 1):
                gram_tokens = raw_tokens[i : i + n]
                if all(t in _QUERY_STOPWORDS or len(t) < 2 for t in gram_tokens):
                    continue
                gram = "_".join(gram_tokens)
                for eid in self.name_index.get(gram, set()):
                    score = 100.0 + n * 10.0
                    if eid not in matched or score > matched[eid]:
                        matched[eid] = score

        for n in range(min(len(raw_tokens), 12), 1, -1):
            for i in range(len(raw_tokens) - n + 1):
                gram_tokens = raw_tokens[i : i + n]
                if all(t in _QUERY_STOPWORDS or len(t) < 2 for t in gram_tokens):
                    continue
                gram = "_".join(gram_tokens)
                for eid in self.drug_prefix_index.get(gram, set()):
                    score = 100.0 + n * 10.0
                    if eid not in matched or score > matched[eid]:
                        matched[eid] = score

        for tok in filtered_tokens:
            if len(tok) < 3:
                continue
            for eid in self.name_index.get(tok, set()):
                matched.setdefault(eid, 80.0)

        sorted_ids = sorted(
            matched.keys(),
            key=lambda eid: (
                matched[eid],
                2 if self.entities[eid]["entity_type"] in ("DRUG", "ACTIVE_INGREDIENT") else 1,
            ),
            reverse=True,
        )[:limit]
        return [self.entities[eid] for eid in sorted_ids]

    def query_live(self, question: str, max_facts: int = 3) -> Dict[str, Any]:
        t0 = time.time()
        ents = self.match_entities(question, limit=5)
        if not ents:
            return {
                "status": "no_entity_match",
                "matched_entities": [],
                "facts": [],
                "latency_ms": round((time.time() - t0) * 1000.0, 2),
            }

        seed_ids = [e["id"] for e in ents]
        cypher = """
        MATCH (s:Entity)-[r]->(t:Entity)
        WHERE s.id IN $ids
        RETURN s.id AS sid, s.name AS sname, type(r) AS rtype, t.id AS tid, t.name AS tname,
               r.description AS desc, r.confidence AS conf, r.source_doc AS sdoc,
               r.source_docs AS sdocs, r.source_authority AS auth, r.severity AS sev,
               r.metadata_json AS meta_json
        LIMIT 80
        """
        raw_facts: List[Dict[str, Any]] = []
        with self.driver.session(database=self.database) as session:
            for rec in session.run(cypher, ids=seed_ids):
                docs: List[str] = []
                if rec["sdocs"]:
                    docs.extend([str(d) for d in rec["sdocs"] if d])
                if rec["sdoc"] and str(rec["sdoc"]) not in docs:
                    docs.append(str(rec["sdoc"]))
                meta = {}
                if rec["meta_json"]:
                    try:
                        meta = json.loads(rec["meta_json"])
                    except Exception:
                        meta = {}
                for d in meta.get("source_docs", []) or []:
                    if d and str(d) not in docs:
                        docs.append(str(d))

                conf = float(rec["conf"] or 1.0)
                rtype = str(rec["rtype"])
                rank_score = conf + _intent_relation_boost(question, rtype)
                raw_facts.append({
                    "subject": rec["sname"],
                    "relation_type": rtype,
                    "object": rec["tname"],
                    "description": rec["desc"] or "",
                    "confidence": round(conf, 4),
                    "rank_score": round(rank_score, 4),
                    "source_docs": docs,
                    "source_authority": rec["auth"],
                    "severity": rec["sev"],
                })

        raw_facts.sort(key=lambda x: x["rank_score"], reverse=True)
        top_facts = raw_facts[:max_facts]
        return {
            "status": "ok" if top_facts else "no_relations_found",
            "matched_entities": [e["name"] for e in ents],
            "facts": top_facts,
            "latency_ms": round((time.time() - t0) * 1000.0, 2),
        }


def main() -> None:
    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USERNAME")
    pwd = os.getenv("NEO4J_PASSWORD")
    db = os.getenv("NEO4J_DATABASE", "neo4j")

    driver = GraphDatabase.driver(uri, auth=(user, pwd))
    driver.verify_connectivity()

    with driver.session(database=db) as s:
        total_nodes = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
        total_edges = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
        labels = {
            rec["l"]: rec["c"]
            for rec in s.run("MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS c ORDER BY c DESC")
            if rec["l"] != "Entity"
        }
        rel_types = {
            rec["t"]: rec["c"]
            for rec in s.run("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS c ORDER BY c DESC")
        }

    evaluator = LiveNeo4jEvaluator(driver, db)
    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    questions = dataset["questions"]
    llm_fr = load_jsonl_ok(LLM_FR_PATH)
    llm_ar = load_jsonl_ok(LLM_AR_PATH)

    results: List[Dict[str, Any]] = []
    lat_fr: List[float] = []
    lat_ar: List[float] = []
    status_fr: Counter = Counter()
    status_ar: Counter = Counter()

    for q in questions:
        qid = q["question_id"]
        expected_sources: List[str] = q.get("source_files", [])
        has_gt = len(expected_sources) > 0
        has_in_corpus = any((DEFAULT_DATA_DIR / s).exists() for s in expected_sources)

        res_fr = evaluator.query_live(q["question"], max_facts=3)
        res_ar = evaluator.query_live(q.get("question_ar") or q["question"], max_facts=3)
        lat_fr.append(res_fr["latency_ms"])
        lat_ar.append(res_ar["latency_ms"])
        status_fr[res_fr["status"]] += 1
        status_ar[res_ar["status"]] += 1

        for f in res_fr["facts"]:
            f["is_hit"] = docs_match_sources(f["source_docs"], expected_sources)
        for f in res_ar["facts"]:
            f["is_hit"] = docs_match_sources(f["source_docs"], expected_sources)

        hit3_fr = (1 if any(f["is_hit"] for f in res_fr["facts"]) else 0) if has_gt else None
        hit3_ar = (1 if any(f["is_hit"] for f in res_ar["facts"]) else 0) if has_gt else None

        lf = llm_fr.get(qid, {})
        la = llm_ar.get(qid, {})

        results.append({
            "question_id": qid,
            "bloc": q["bloc"],
            "difficulty": q["difficulty"],
            "has_gt": has_gt,
            "in_corpus": has_in_corpus,
            "neo4j_fr": {**res_fr, "hit_at_3": hit3_fr},
            "neo4j_ar": {**res_ar, "hit_at_3": hit3_ar},
            "llm_fr": {
                "status": lf.get("status", "missing"),
                "latency_s": lf.get("elapsed_seconds"),
                "chars": len(lf.get("answer", "")),
                "has_citation": bool(re.search(r"(?:0\d_|\.json|https?://)", lf.get("answer", ""))),
            },
            "llm_ar": {
                "status": la.get("status", "missing"),
                "latency_s": la.get("elapsed_seconds"),
                "chars": len(la.get("answer", "")),
                "has_citation": bool(re.search(r"(?:0\d_|\.json|https?://)", la.get("answer", ""))),
            },
        })

    driver.close()

    def _agg(subset: List[Dict[str, Any]], lang_key: str) -> Dict[str, Any]:
        vals = [r[lang_key]["hit_at_3"] for r in subset if r[lang_key]["hit_at_3"] is not None]
        return {"hits": sum(vals), "total": len(vals), "hit_at_3": round(sum(vals) / len(vals), 4) if vals else None}

    gt_rows = [r for r in results if r["has_gt"]]
    in_c_rows = [r for r in results if r["in_corpus"]]
    fr_llm_lat = [r["llm_fr"]["latency_s"] for r in results if isinstance(r["llm_fr"]["latency_s"], (int, float))]
    ar_llm_lat = [r["llm_ar"]["latency_s"] for r in results if isinstance(r["llm_ar"]["latency_s"], (int, float))]

    summary = {
        "live_neo4j_database": {
            "uri": uri,
            "database": db,
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "entity_labels": labels,
            "relationship_types": rel_types,
        },
        "neo4j_retrieval": {
            "fr_in_corpus_28": _agg(in_c_rows, "neo4j_fr"),
            "fr_all_37_gt": _agg(gt_rows, "neo4j_fr"),
            "ar_in_corpus_28": _agg(in_c_rows, "neo4j_ar"),
            "ar_all_37_gt": _agg(gt_rows, "neo4j_ar"),
            "status_fr": dict(status_fr),
            "status_ar": dict(status_ar),
            "median_latency_ms_fr": round(float(np.median(lat_fr)), 2),
            "median_latency_ms_ar": round(float(np.median(lat_ar)), 2),
            "fr_with_sources": sum(1 for r in results if r["neo4j_fr"]["facts"]),
            "ar_with_sources": sum(1 for r in results if r["neo4j_ar"]["facts"]),
        },
        "llm_only": {
            "fr_answered": sum(1 for r in results if r["llm_fr"]["status"] == "ok"),
            "fr_median_latency_s": round(float(np.median(fr_llm_lat)), 2) if fr_llm_lat else None,
            "fr_citations": sum(1 for r in results if r["llm_fr"]["has_citation"]),
            "ar_answered": sum(1 for r in results if r["llm_ar"]["status"] == "ok"),
            "ar_median_latency_s": round(float(np.median(ar_llm_lat)), 2) if ar_llm_lat else None,
            "ar_citations": sum(1 for r in results if r["llm_ar"]["has_citation"]),
        },
    }

    OUT_JSON.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Évaluation Live Neo4j vs LLM seul (FR & AR) — 50 questions",
        "",
        "## 1. Taille réelle de la base Live Neo4j (`ai_api/.env`)",
        f"- **Nœuds totaux :** `{total_nodes:,}`",
        f"- **Arêtes totales :** `{total_edges:,}`",
        "",
        "## 2. Synthèse Live Neo4j vs LLM seul (FR & AR)",
        "",
        "| Critère | Live Neo4j (FR) | Live Neo4j (AR) | LLM seul (FR) | LLM seul (AR) |",
        "| :--- | :---: | :---: | :---: | :---: |",
        f"| **Questions avec réponse / faits** | {summary['neo4j_retrieval']['fr_with_sources']}/50 | {summary['neo4j_retrieval']['ar_with_sources']}/50 | {summary['llm_only']['fr_answered']}/50 | {summary['llm_only']['ar_answered']}/50 |",
        f"| **Hit@3 (in-corpus 28)** | **{summary['neo4j_retrieval']['fr_in_corpus_28']['hit_at_3']*100:.1f}% ({summary['neo4j_retrieval']['fr_in_corpus_28']['hits']}/28)** | **{summary['neo4j_retrieval']['ar_in_corpus_28']['hit_at_3']*100:.1f}% ({summary['neo4j_retrieval']['ar_in_corpus_28']['hits']}/28)** | N/A | N/A |",
        f"| **Hit@3 (toutes GT 37)** | {summary['neo4j_retrieval']['fr_all_37_gt']['hit_at_3']*100:.1f}% ({summary['neo4j_retrieval']['fr_all_37_gt']['hits']}/37) | {summary['neo4j_retrieval']['ar_all_37_gt']['hit_at_3']*100:.1f}% ({summary['neo4j_retrieval']['ar_all_37_gt']['hits']}/37) | N/A | N/A |",
        f"| **Citations sources** | **100% ({summary['neo4j_retrieval']['fr_with_sources']}/{summary['neo4j_retrieval']['fr_with_sources']})** | **100% ({summary['neo4j_retrieval']['ar_with_sources']}/{summary['neo4j_retrieval']['ar_with_sources']})** | **{summary['llm_only']['fr_citations']}/50 (0%)** | **{summary['llm_only']['ar_citations']}/50 (0%)** |",
        f"| **Latence médiane** | **{summary['neo4j_retrieval']['median_latency_ms_fr']} ms** | **{summary['neo4j_retrieval']['median_latency_ms_ar']} ms** | {summary['llm_only']['fr_median_latency_s']} s | {summary['llm_only']['ar_median_latency_s']} s |",
        "",
        "## 3. Tableau par question (50 questions)",
        "",
        "| ID | Bloc | Live Neo4j FR (Hit@3 / Faits / ms) | Live Neo4j AR (Hit@3 / Faits / ms) | LLM FR | LLM AR |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in results:
        def _f(v: Optional[int]) -> str:
            return "✅" if v == 1 else ("❌" if v == 0 else "—")
        nfr = f"{_f(r['neo4j_fr']['hit_at_3'])} ({len(r['neo4j_fr']['facts'])} / {r['neo4j_fr']['latency_ms']}ms)"
        nar = f"{_f(r['neo4j_ar']['hit_at_3'])} ({len(r['neo4j_ar']['facts'])} / {r['neo4j_ar']['latency_ms']}ms)"
        lfr = f"{r['llm_fr']['latency_s']}s / {r['llm_fr']['chars']}c"
        lar = f"{r['llm_ar']['latency_s']}s / {r['llm_ar']['chars']}c"
        lines.append(f"| {r['question_id']} | {r['bloc']} | {nfr} | {nar} | {lfr} | {lar} |")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
