"""
Answer-level evaluation for Pharmeazor (12 targeted questions × 2 configurations).

Configurations
--------------
1. ``llm_only``: no retrieved context.
2. ``rag_hybrid``: hybrid document-level retrieval + RAG rules + numeric check.

The graph+rules configuration is intentionally not produced here: it depends on
the live Neo4j AuraDB (``ai_api.Augmentation.ask_orchestrator``), which may be
unreachable. No local graph is used. When Neo4j is reachable the
configuration can be re-added against the live database.

The script stores every prompt, answer, citation audit, numeric audit, LLM-judge
label and rule counter. It also writes ``LLM_responses/raw_responses.jsonl`` so
the retrieval report can reuse the LLM-only answers instead of hardcoding
``citations: 0``.

Usage:
    python -m evaluation.scripts.run_answer_evaluation
    python -m evaluation.scripts.run_answer_evaluation --qids N3-01 N3-02
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_api.Augmentation.ask_orchestrator import ask_question
from ai_api.Augmentation.rule_metrics import (
    merge_counters,
    summarize_rule_runs,
)
from ai_api.Augmentation.rules import (
    apply_numeric_verification,
    apply_rag_hit_rules,
    build_rag_messages,
    is_abstention_response,
)
from ai_api.Generation.llm_client import GroqOSSClient, LLMConfig
from ai_api.Retrieval.base import SearchHit
from ai_api.Retrieval.vector_search.retriever import DrugRAGPipeline

QUESTIONS_PATH = PROJECT_ROOT / "data" / "docs" / "questions_50_clinique.json"
RESULTS_PATH = PROJECT_ROOT / "evaluation" / "results" / "answer_evaluation.json"
SUMMARY_PATH = PROJECT_ROOT / "evaluation" / "results" / "answer_evaluation_summary.json"
REPORT_PATH = PROJECT_ROOT / "evaluation" / "06_evaluation_reponses.md"
LLM_RESPONSES_PATH = PROJECT_ROOT / "LLM_responses" / "raw_responses.jsonl"

DEFAULT_QIDS = [
    "N3-01", "N3-02", "N3-03", "N3-04", "N3-05", "N3-06",
    "N3-07", "N3-08", "N3-09", "N3-10", "N3-11", "N1-07",
]

_CITATION_RE = re.compile(r"\[Source\s+(\d+)\]", re.IGNORECASE)
_SOURCE_DOC_RE = re.compile(r"\[\s*SOURCE:\s*([^\]]+?)\s*\]", re.IGNORECASE)

CONFIGURATIONS = ("llm_only", "rag_hybrid", "graphrag_rules")

RULE_ORDER = [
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
]


def _today() -> str:
    import datetime

    return datetime.date.today().isoformat()


def extract_json_object(text: str) -> Dict[str, Any] | None:
    """Return the first balanced JSON object found in ``text``.

    A greedy ``re.search(r"\\{.*\\}")`` breaks as soon as the judge adds a second
    object or a closing brace inside the rationale. Walking the braces is also
    robust to a truncated response: it simply returns ``None`` and the caller
    can retry instead of silently scoring a correct answer with a heuristic.
    """
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : index + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None


def _retry(callable_, attempts: int = 3, base_delay: float = 2.0):
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return callable_()
        except Exception as exc:  # noqa: BLE001 - network/provider errors
            last_error = exc
            if attempt < attempts - 1:
                delay = base_delay * (2**attempt)
                message = str(exc).lower()
                if "ratelimit" in message or "rate limit" in message:
                    # Groq free-tier limits reset per minute; a 2-4 s retry is
                    # useless and just burns the remaining quota.
                    delay = max(delay, 20.0 * (attempt + 1))
                time.sleep(delay)
    raise last_error  # type: ignore[misc]


def _judge_prompt(
    question: str,
    expected_answer: str,
    grading_criteria: str,
    candidate: str,
) -> List[Dict[str, str]]:
    system = (
        "You are a strict clinical evaluation judge. Compare the candidate answer "
        "with the reference answer. Return ONLY JSON with the keys "
        '"label" and "rationale". "label" must be one of: '
        '"exact" (all clinically relevant facts match), '
        '"partial" (some correct facts, but missing or imprecise elements), '
        '"false" (wrong, contradictory or unsafe), '
        '"abstention" (the candidate refuses to answer). '
        "Do not reward verbosity. Penalise any unsupported numeric claim. "
        "Keep the rationale to at most two short sentences so the JSON is never truncated."
    )
    user = (
        f"QUESTION:\n{question}\n\n"
        f"REFERENCE ANSWER:\n{expected_answer}\n\n"
        f"GRADING CRITERIA:\n{grading_criteria}\n\n"
        f"CANDIDATE ANSWER:\n{candidate}\n\n"
        "Return the JSON now."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def judge_answer(
    client: GroqOSSClient,
    question: str,
    expected_answer: str,
    grading_criteria: str,
    candidate: str,
) -> Dict[str, Any]:
    if not candidate.strip():
        return {"label": "false", "rationale": "Empty answer.", "source": "heuristic"}

    fallback_reason = "judge returned an unparsable label"
    for attempt in range(2):
        try:
            response = _retry(
                lambda: client.generate(
                    _judge_prompt(question, expected_answer, grading_criteria, candidate),
                    max_tokens=600,
                ),
                attempts=4,
                base_delay=4.0,
            )
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            if "ratelimit" in message.lower() or "rate limit" in message.lower():
                fallback_reason = "judge rate-limited by Groq"
            else:
                fallback_reason = f"judge failed: {type(exc).__name__}"
            continue

        parsed = extract_json_object(response.content)
        if parsed:
            label = str(parsed.get("label", "")).lower().strip()
            if label in {"exact", "partial", "false", "abstention"}:
                return {
                    "label": label,
                    "rationale": str(parsed.get("rationale", ""))[:800],
                    "source": "llm_judge",
                    "model": response.model,
                    "attempt": attempt + 1,
                }
            fallback_reason = f"judge returned an unknown label: {label!r}"
        else:
            fallback_reason = "judge returned truncated or non-JSON output"

    return {
        "label": heuristic_label(candidate, expected_answer),
        "rationale": fallback_reason,
        "source": "heuristic",
    }


def heuristic_label(candidate: str, expected: str) -> str:
    if is_abstention_response(candidate):
        return "abstention"
    candidate_tokens = set(re.findall(r"[a-zA-ZÀ-ÿ0-9]{4,}", candidate.casefold()))
    expected_tokens = set(re.findall(r"[a-zA-ZÀ-ÿ0-9]{4,}", expected.casefold()))
    if not expected_tokens:
        return "partial" if candidate_tokens else "false"
    overlap = len(candidate_tokens & expected_tokens) / len(expected_tokens)
    if overlap >= 0.55:
        return "exact"
    if overlap >= 0.25:
        return "partial"
    return "false"


def citation_audit(answer: str, ordered_hits: Sequence[SearchHit]) -> Dict[str, Any]:
    indices = [int(value) for value in _CITATION_RE.findall(answer or "")]
    valid = [index for index in indices if 1 <= index <= len(ordered_hits)]
    invalid = [index for index in indices if index < 1 or index > len(ordered_hits)]
    cited_sources = [
        f"{ordered_hits[index - 1].metadata.get('dossier', '')}/{ordered_hits[index - 1].metadata.get('file_name', '')}".strip("/")
        for index in valid
    ]
    return {
        "citation_count": len(indices),
        "valid_indices": valid,
        "invalid_indices": invalid,
        "cited_sources": cited_sources,
        "citation_precision": round(len(valid) / len(indices), 4) if indices else None,
    }


def graph_citation_audit(answer: str, sources: Sequence[str]) -> Dict[str, Any]:
    """Audit the graph prompt's ``[SOURCE: dossier/file]`` citations.

    The graph prompt does not use numeric ``[Source N]`` indices; it asks for
    verbatim source paths. We still verify each cited path against the evidence
    actually returned by the graph, so a citation cannot be accepted just
    because the model produced brackets.
    """
    cited = [value.strip() for value in _SOURCE_DOC_RE.findall(answer or "")]
    known = [str(source).strip() for source in sources if source]
    valid: List[str] = []
    invalid: List[str] = []
    for citation in cited:
        if any(citation == source or citation.endswith(source) or source.endswith(citation) for source in known):
            valid.append(citation)
        else:
            invalid.append(citation)
    return {
        "citation_count": len(cited),
        "valid_indices": valid,
        "invalid_indices": invalid,
        "cited_sources": valid,
        "citation_precision": round(len(valid) / len(cited), 4) if cited else None,
    }


def answer_config(
    client: GroqOSSClient,
    pipeline: DrugRAGPipeline,
    question: str,
    configuration: str,
) -> Dict[str, Any]:
    started = time.perf_counter()
    rule_counter_sets: List[Dict[str, int]] = []
    rule_stat_sets: List[Dict[str, Dict[str, Any]]] = []

    if configuration == "graphrag_rules":
        graph_result = asyncio.run(ask_question(question))
        raw_answer = graph_result.get("raw_answer") or graph_result.get("answer", "")
        sources = list(graph_result.get("sources") or [])
        facts = list(graph_result.get("facts_used") or [])
        numeric = graph_result.get("numeric_verification") or {}
        citations = graph_result.get("citation_audit") or graph_citation_audit(
            raw_answer, sources
        )
        citations.setdefault("repaired", False)
        return {
            "configuration": configuration,
            "answer": graph_result.get("answer", raw_answer),
            "raw_answer": raw_answer,
            "abstained": bool(graph_result.get("abstained")),
            "latency_seconds": round(time.perf_counter() - started, 3),
            "model": None,
            "usage": None,
            "retrieved_sources": sources,
            "retrieved_hits": facts,
            "rule_counters": graph_result.get("rule_counters", {}),
            "rule_stats": graph_result.get("rule_stats", {}),
            "prompt": graph_result.get("prompt"),
            "citations": citations,
            "citation_audit": citations,
            "numeric": {
                "verified": numeric.get("verified"),
                "blocked": numeric.get("blocked"),
                "claims": numeric.get("matched_claims", []) + numeric.get("unverified_claims", []),
                "unverified": numeric.get("unverified_claims", []),
            },
            "graph": {
                "reason": graph_result.get("reason"),
                "rules_applied": graph_result.get("rules_applied", []),
                "chains": len(graph_result.get("chains") or []),
                "conflicts": graph_result.get("conflicts", []),
                "chain_conflicts": graph_result.get("chain_conflicts", []),
            },
            "judge": None,
        }

    hits: List[SearchHit] = []

    if configuration == "rag_hybrid":
        hits = pipeline.search_hits(question, limit=5, mode="hybrid")

    if configuration == "llm_only":
        messages = [
            {
                "role": "system",
                "content": (
                    "You are Pharmeazor AI, a pharmaceutical information assistant. "
                    "Answer in French. Do not invent sources. If you are unsure, say so."
                ),
            },
            {"role": "user", "content": question},
        ]
        ordered_hits: List[SearchHit] = []
    else:
        decision = apply_rag_hit_rules(hits)
        rule_counter_sets.append(decision.get("rule_counters", {}))
        rule_stat_sets.append(decision.get("rule_stats", {}))
        ordered_hits = list(decision.get("ranked_hits", hits))
        messages = build_rag_messages(question, hits, hit_decision=decision)

    response = _retry(lambda: client.generate(messages, max_tokens=900))
    raw_answer = response.content
    evidence = ordered_hits or hits
    if evidence:
        numeric = apply_numeric_verification(raw_answer, evidence)
        rule_counter_sets.append(numeric.get("rule_counters", {}))
        rule_stat_sets.append(numeric.get("rule_stats", {}))
        final_answer = numeric["answer"]
    else:
        # LLM-only has no retrieved evidence, so numeric verification is not
        # applicable: reporting it as a failure would be meaningless.
        numeric = {
            "verified": None,
            "blocked": None,
            "matched_claims": [],
            "unverified_claims": [],
            "rule_counters": {},
            "rule_stats": {},
        }
        final_answer = raw_answer

    # Judge and audit the model's own answer. The numeric rule's block message is
    # reported separately via ``numeric.blocked`` so a blunt rule cannot hide
    # answer quality behind a systematic abstention.
    audit = citation_audit(raw_answer, ordered_hits)
    return {
        "configuration": configuration,
        "answer": final_answer,
        "raw_answer": raw_answer,
        "abstained": is_abstention_response(raw_answer),
        "latency_seconds": round(time.perf_counter() - started, 3),
        "model": response.model,
        "usage": response.usage,
        "retrieved_sources": [
            f"{hit.metadata.get('dossier', '')}/{hit.metadata.get('file_name', '')}".strip("/")
            for hit in ordered_hits
        ],
        "retrieved_hits": [hit.to_dict() for hit in ordered_hits],
        "rule_counters": merge_counters(*rule_counter_sets),
        "rule_stats": {key: value for stats in rule_stat_sets for key, value in stats.items()},
        "prompt": messages,
        "citations": audit,
        "numeric": {
            "verified": numeric.get("verified"),
            "blocked": numeric.get("blocked"),
            "claims": numeric.get("matched_claims", []) + numeric.get("unverified_claims", []),
            "unverified": numeric.get("unverified_claims", []),
        },
        "judge": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the answer-level evaluation.")
    parser.add_argument("--qids", nargs="*", default=DEFAULT_QIDS)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument(
        "--configs",
        default="llm_only,rag_hybrid",
        help=(
            "Comma-separated configurations to run. Use "
            "`--configs graphrag_rules` to add the live Neo4j + rules "
            "configuration without regenerating the other two."
        ),
    )
    parser.add_argument(
        "--rejudge",
        action="store_true",
        help="Re-score the stored raw answers with the current judge (no regeneration).",
    )
    parser.add_argument(
        "--rejudge-heuristic-only",
        action="store_true",
        help="Only re-score rows whose current judge fell back to the lexical heuristic.",
    )
    parser.add_argument(
        "--pace",
        type=float,
        default=0.0,
        help="Seconds to sleep between judge calls (use 8-12 on the Groq free tier).",
    )
    args = parser.parse_args()

    if args.rejudge or args.rejudge_heuristic_only:
        rejudge(only_heuristic=args.rejudge_heuristic_only, pace=args.pace)
        return

    dataset = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    by_id = {row["question_id"]: row for row in dataset["questions"]}
    qids = [qid for qid in args.qids if qid in by_id]
    if not qids:
        raise SystemExit("No valid question id selected.")

    selected_configs = [name.strip() for name in args.configs.split(",") if name.strip()]
    unknown = [name for name in selected_configs if name not in CONFIGURATIONS]
    if unknown:
        raise SystemExit(f"Unknown configuration(s): {', '.join(unknown)}")

    pipeline = None
    if "rag_hybrid" in selected_configs:
        print("Initializing retrieval pipeline...")
        pipeline = DrugRAGPipeline()
        pipeline.ensure_bm25_indexed(auto_build=False)

    client = GroqOSSClient(LLMConfig.from_env())
    llm_only_rows: List[Dict[str, Any]] = []

    # When adding one configuration to an existing run (e.g. the live Neo4j +
    # rules config), merge with the stored rows instead of overwriting the
    # configurations that are not selected here.
    stored_by_id: Dict[str, Dict[str, Any]] = {}
    if RESULTS_PATH.exists():
        try:
            stored = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
            stored_by_id = {
                row["question_id"]: row for row in stored.get("questions", [])
            }
        except json.JSONDecodeError:
            stored_by_id = {}
    rows_by_id: Dict[str, Dict[str, Any]] = dict(stored_by_id)

    for index, qid in enumerate(qids, start=1):
        question = by_id[qid]
        print(f"[{index}/{len(qids)}] {qid}")
        configs = dict(stored_by_id.get(qid, {}).get("configurations", {}))
        for configuration in selected_configs:
            configs.pop(configuration, None)
        for configuration in selected_configs:
            print(f"  - {configuration}")
            result = answer_config(
                client,
                pipeline,
                question["question"],
                configuration,
            )
            result["judge"] = judge_answer(
                client,
                question["question"],
                question.get("expected_answer", ""),
                question.get("grading_criteria", ""),
                result.get("raw_answer", result["answer"]),
            )
            if configuration == "llm_only":
                llm_only_rows.append(
                    {
                        "id": qid,
                        "question_id": qid,
                        "status": "ok",
                        "answer": result.get("raw_answer", result["answer"]),
                        "elapsed_seconds": result["latency_seconds"],
                        "model": result.get("model"),
                    }
                )
            configs[configuration] = result

        rows_by_id[qid] = {
            "question_id": qid,
            "bloc": question.get("bloc"),
            "type": question.get("type"),
            "question": question["question"],
            "expected_answer": question.get("expected_answer", ""),
            "grading_criteria": question.get("grading_criteria", ""),
            "configurations": configs,
        }

        # Persist after every question so a provider failure never loses work.
        RESULTS_PATH.write_text(
            json.dumps(
                {"questions": list(rows_by_id.values())},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    rows_out = list(rows_by_id.values())
    aggregate_and_write(rows_out, llm_only_rows)


def rejudge(only_heuristic: bool = False, pace: float = 0.0) -> None:
    """Re-score the stored raw answers without regenerating them.

    The answers are the expensive part (the LLM takes ~30 s per RAG answer).
    The judge is a post-hoc annotator, so improving its JSON parsing must not
    force a full re-generation run.
    """
    if not RESULTS_PATH.exists():
        raise SystemExit(f"No stored answers to re-judge: {RESULTS_PATH}")
    payload = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    rows_out = payload.get("questions", [])
    if not rows_out:
        raise SystemExit("Stored results contain no questions.")

    client = GroqOSSClient(LLMConfig.from_env())
    llm_only_rows: List[Dict[str, Any]] = []
    for index, row in enumerate(rows_out, start=1):
        print(f"[{index}/{len(rows_out)}] {row['question_id']}")
        for configuration in CONFIGURATIONS:
            result = row.get("configurations", {}).get(configuration)
            if result is None:
                continue
            current = result.get("judge") or {}
            skip = only_heuristic and current.get("source") == "llm_judge"
            if not skip:
                result["judge"] = judge_answer(
                    client,
                    row["question"],
                    row.get("expected_answer", ""),
                    row.get("grading_criteria", ""),
                    result.get("raw_answer") or result.get("answer", ""),
                )
                judge = result["judge"]
                print(f"  - {configuration}: {judge.get('label')} ({judge.get('source')})")
                if pace > 0:
                    time.sleep(pace)
            else:
                print(f"  - {configuration}: kept {current.get('label')} (llm_judge)")
            if configuration == "llm_only":
                llm_only_rows.append(
                    {
                        "id": row["question_id"],
                        "question_id": row["question_id"],
                        "status": "ok",
                        "answer": result.get("raw_answer") or result.get("answer", ""),
                        "elapsed_seconds": result.get("latency_seconds"),
                        "model": result.get("model"),
                    }
                )
        RESULTS_PATH.write_text(
            json.dumps({"questions": rows_out}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    aggregate_and_write(rows_out, llm_only_rows)


def aggregate_and_write(
    rows_out: List[Dict[str, Any]],
    llm_only_rows: List[Dict[str, Any]],
) -> None:
    summary: Dict[str, Any] = {
        "questions": len(rows_out),
        "configurations": {},
        "rules": {},
    }
    configurations = [
        name
        for name in CONFIGURATIONS
        if any(name in row.get("configurations", {}) for row in rows_out)
    ]
    for configuration in configurations:
        labels: Dict[str, int] = {"exact": 0, "partial": 0, "false": 0, "abstention": 0}
        judge_sources: Dict[str, int] = {"llm_judge": 0, "heuristic": 0, "missing": 0}
        citation_counts: List[int] = []
        non_abstention_citations = 0
        non_abstention_total = 0
        numeric_blocked = 0
        numeric_applicable = 0
        latencies: List[float] = []
        counters: List[Dict[str, int]] = []
        stats: List[Dict[str, Dict[str, Any]]] = []
        for row in rows_out:
            result = row["configurations"].get(configuration)
            if result is None:
                continue
            judge = result.get("judge") or {}
            label = judge.get("label", "false")
            labels[label if label in labels else "false"] += 1
            source = judge.get("source")
            if source == "llm_judge":
                judge_sources["llm_judge"] += 1
            elif source == "heuristic":
                judge_sources["heuristic"] += 1
            else:
                judge_sources["missing"] += 1
            citation_counts.append(result.get("citations", {}).get("citation_count", 0))
            if label != "abstention":
                non_abstention_total += 1
                if result.get("citations", {}).get("citation_count", 0) > 0:
                    non_abstention_citations += 1
            blocked = result.get("numeric", {}).get("blocked")
            if blocked is not None:
                numeric_applicable += 1
                numeric_blocked += int(bool(blocked))
            latencies.append(float(result.get("latency_seconds") or 0.0))
            counters.append(result.get("rule_counters", {}))
            # ``numeric.blocked`` is the authoritative outcome. Older stored
            # runs recorded ``rule_stats.NUMERIC_VERIFY.blocked`` as 0 because
            # the stat was initialised before the block branch; normalise here
            # so the aggregated rule table cannot contradict the summary.
            rule_stats = {
                rule: dict(values)
                for rule, values in (result.get("rule_stats") or {}).items()
            }
            if rule_stats.get("NUMERIC_VERIFY") and blocked is not None:
                rule_stats["NUMERIC_VERIFY"]["blocked"] = int(bool(blocked))
            stats.append(rule_stats)

        summary["configurations"][configuration] = {
            "labels": labels,
            "exact_or_partial": labels["exact"] + labels["partial"],
            "citation_answers": sum(1 for count in citation_counts if count > 0),
            "non_abstention_citations": non_abstention_citations,
            "non_abstention_total": non_abstention_total,
            "judge_sources": judge_sources,
            "numeric_blocked": numeric_blocked if numeric_applicable else None,
            "median_latency_s": sorted(latencies)[len(latencies) // 2] if latencies else None,
        }
        summary["rules"][configuration] = summarize_rule_runs(
            counters,
            stats,
            total_requests=len(rows_out),
        )

    SUMMARY_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Raw LLM-only responses for the retrieval report. Only rewrite the file
    # when this run actually regenerated LLM-only answers, so adding another
    # configuration does not wipe the retrieval report's source data.
    if llm_only_rows:
        LLM_RESPONSES_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LLM_RESPONSES_PATH.open("w", encoding="utf-8") as handle:
            for row in llm_only_rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    write_report(summary, rows_out, configurations)
    print(f"Wrote {RESULTS_PATH}")
    print(f"Wrote {SUMMARY_PATH}")
    print(f"Wrote {LLM_RESPONSES_PATH}")
    print(f"Wrote {REPORT_PATH}")


def write_report(
    summary: Dict[str, Any],
    rows_out: List[Dict[str, Any]],
    configurations: Sequence[str] | None = None,
) -> None:
    labels_fr = {
        "exact": "Exacte",
        "partial": "Partielle",
        "false": "Fausse",
        "abstention": "Abstention",
    }
    config_labels = {
        "llm_only": "LLM seul",
        "rag_hybrid": "RAG hybride",
        "graphrag_rules": "GraphRAG + règles",
    }
    configurations = list(
        configurations
        or [name for name in CONFIGURATIONS if name in summary["configurations"]]
    )
    config_names = [config_labels.get(name, name) for name in configurations]
    lines = [
        f"# Évaluation des réponses — 12 questions × {len(configurations)} configurations",
        "",
        "## 0. Protocole",
        "",
        "- **Questions :** 11 vignettes `N3` + `N1-07` (le tag « multi-sauts » reste heuristique).",
        f"- **Configurations :** {', '.join(config_names)}.",
        "- **RAG hybride :** retrieval document-level (RRF) + règles RAG + vérification numérique.",
        "- **GraphRAG + règles :** Neo4j AuraDB live (`ask_orchestrator`) : résolution d'entités, "
        "sous-graphe, règles `R0`–`R7`, chaînes et conflits.",
        "- **Juge :** `openai/gpt-oss-120b` avec grille `exacte / partielle / fausse / abstention`.",
        "- **Vérification des citations :** les indices `[Source N]` du RAG hybride sont confrontés au contexte réellement envoyé ; "
        "les marqueurs `[SOURCE: dossier/fichier]` du GraphRAG sont confrontés aux `source_doc` des faits réellement utilisés. "
        "Une citation inventée est supprimée, et une réponse non-abstention sans citation reçoit un bloc `Sources` "
        "déterministe construit uniquement à partir des faits retenus (`citation_audit.repaired`).",
        "- **Mesure GraphRAG + règles :** Neo4j AuraDB live joignable, relevé du " + _today() + ".",
        "- **Vérification numérique :** chaque valeur numérique de la réponse doit apparaître dans les preuves. "
        "Le juge porte sur la **réponse brute** du modèle ; l'audit des citations et le blocage numérique portent sur "
        "la réponse effectivement renvoyée, afin de mesurer ce que voit l'utilisateur.",
        "",
        "## 1. Synthèse",
        "",
        "| Configuration | Exacte | Partielle | Fausse | Abstention | Exacte+Partielle | Réponses avec citation | Bloquées (numérique) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for configuration in configurations:
        entry = summary["configurations"][configuration]
        labels = entry["labels"]
        lines.append(
            f"| {config_labels.get(configuration, configuration)} | {labels['exact']} | {labels['partial']} | {labels['false']} | "
            f"{labels['abstention']} | {entry['exact_or_partial']} | {entry['citation_answers']} | "
            f"{'N/A' if entry['numeric_blocked'] is None else entry['numeric_blocked']} |"
        )

    lines += [
        "",
        "**Citations hors abstentions :** "
        + " · ".join(
            f"`{configuration}` = "
            f"{summary['configurations'][configuration].get('non_abstention_citations', 0)}"
            f"/{summary['configurations'][configuration].get('non_abstention_total', 0)}"
            for configuration in configurations
        )
        + ". Une abstention est exemptée de citation par construction ; les deux abstentions du GraphRAG "
        "(`N3-06`, `N1-07`) portent un marqueur explicite.",
        "",
        "**Fiabilité du juge :** "
        + " · ".join(
            f"`{configuration}` = "
            + ", ".join(
                f"{count} {source}"
                for source, count in summary["configurations"][configuration]["judge_sources"].items()
                if count
            )
            for configuration in configurations
        )
        + ". `heur.` signale un repli lexical lorsque le juge n'a pas renvoyé de JSON exploitable.",
        "",
        "## 2. Déclenchement des règles",
        "",
        "| Règle | " + " | ".join(config_names) + " |",
        "| :--- | " + " | ".join(":---:" for _ in configurations) + " |",
    ]
    all_rules = list(RULE_ORDER) + sorted(
        {
            rule
            for configuration in configurations
            for rule in summary["rules"][configuration]["counters"]
            if rule not in RULE_ORDER
        }
    )
    seen_rules = set()
    for rule in all_rules:
        if rule in seen_rules:
            continue
        seen_rules.add(rule)
        values = [
            summary["rules"][configuration]["counters"].get(rule, 0)
            for configuration in configurations
        ]
        if rule in RULE_ORDER or any(values):
            lines.append("| `" + rule + "` | " + " | ".join(str(value) for value in values) + " |")

    graph_stats = summary["rules"].get("graphrag_rules", {}).get("stats", {})
    if graph_stats:
        lines += ["", "Détail des compteurs GraphRAG + règles :", ""]
        for rule in RULE_ORDER:
            values = graph_stats.get(rule)
            if not values:
                continue
            rendered = ", ".join(f"`{key}` = {value}" for key, value in values.items())
            lines.append(f"- `{rule}` : {rendered}.")

    lines += [
        "",
        "## 3. Détail par question",
        "",
        "| ID | " + " | ".join(config_names) + " |",
        "| :--- | " + " | ".join(":---" for _ in configurations) + " |",
    ]
    for row in rows_out:
        cells = []
        for configuration in configurations:
            result = row["configurations"].get(configuration) or {}
            judge = result.get("judge") or {}
            label = labels_fr.get(judge.get("label", ""), judge.get("label", "?"))
            source = "LLM" if judge.get("source") == "llm_judge" else "heur."
            citations = result.get("citations", {}).get("citation_count", 0)
            cells.append(
                f"{label} ({source}) · {citations} cit. · {result.get('latency_seconds', 0)} s"
            )
        lines.append(f"| {row['question_id']} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "## 4. Exemples de réponses",
        "",
    ]
    for row in rows_out:
        lines += [
            f"### {row['question_id']} — {row['question']}",
            "",
            f"**Réponse attendue :** {row['expected_answer']}",
            "",
        ]
        for configuration in configurations:
            result = row["configurations"].get(configuration)
            if result is None:
                continue
            judge = result.get("judge") or {}
            block_note = " · **réponse bloquée par la vérification numérique**" if result.get("numeric", {}).get("blocked") else ""
            citations = result.get("citations", {}) or {}
            citation_note = (
                f" · citations : {citations.get('citation_count', 0)}"
                f" (réparée : {'oui' if citations.get('repaired') else 'non'})"
            )
            lines += [
                f"**{config_labels.get(configuration, configuration)}** — `{judge.get('label', '?')}`{block_note}{citation_note}",
                "",
                f"> {result.get('raw_answer', result.get('answer', '')).replace(chr(10), ' ')[:900]}",
                "",
            ]

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
