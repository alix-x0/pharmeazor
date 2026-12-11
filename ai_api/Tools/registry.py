"""Tool registry, OpenAI/Groq function-calling schemas, and deterministic intent router."""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ai_api.Tools.drug_lookup import drug_name_lookup
from ai_api.Tools.renal_clearance import renal_clearance

ToolFn = Callable[..., Dict[str, Any]]

_TOOL_REGISTRY: Dict[str, ToolFn] = {
    "renal_clearance": renal_clearance,
    "drug_name_lookup": drug_name_lookup,
}

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "renal_clearance",
            "description": (
                "Calculate estimated creatinine clearance (mL/min) using the Cockcroft-Gault "
                "equation from age (years), weight (kg), sex (male/female), and serum creatinine (mg/dL)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "age": {"type": "number", "description": "Patient age in years"},
                    "weight_kg": {"type": "number", "description": "Patient weight in kg"},
                    "sex": {
                        "type": "string",
                        "enum": ["male", "female"],
                        "description": "Biological sex ('male' or 'female')",
                    },
                    "creatinine_mg_dl": {
                        "type": "number",
                        "description": "Serum creatinine in mg/dL",
                    },
                },
                "required": ["age", "weight_kg", "sex", "creatinine_mg_dl"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "drug_name_lookup",
            "description": (
                "Look up a medication brand or generic name in RxNorm to retrieve its "
                "RxCUI and standardized drug concepts."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Drug or brand name to look up"},
                },
                "required": ["name"],
            },
        },
    },
]


def get_tool_callable(name: str) -> Optional[ToolFn]:
    return _TOOL_REGISTRY.get(name)


def execute_tool(name: str, arguments: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run a registered tool safely and return (result_dict, trace_entry)."""
    fn = get_tool_callable(name)
    start = time.perf_counter()
    if fn is None:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        err = f"Unknown tool: {name}"
        result = {"tool": name, "error": err}
        return result, {
            "name": name,
            "arguments": dict(arguments),
            "result": result,
            "latency_ms": latency_ms,
            "error": err,
        }

    try:
        result = fn(**arguments)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        tool_error = result.get("error") if isinstance(result, dict) else None
        return result, {
            "name": name,
            "arguments": dict(arguments),
            "result": result,
            "latency_ms": latency_ms,
            "error": tool_error,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        err = str(exc)
        result = {"tool": name, "error": err}
        return result, {
            "name": name,
            "arguments": dict(arguments),
            "result": result,
            "latency_ms": latency_ms,
            "error": err,
        }


def _extract_renal_args(question: str) -> Optional[Dict[str, Any]]:
    q = question.lower()
    if not any(
        kw in q
        for kw in (
            "cockcroft",
            "clairance",
            "clearance",
            "crcl",
            "créatinine",
            "creatinine",
            "rénal",
            "renal",
        )
    ):
        return None

    age_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:ans|years?|yo)\b", q)
    weight_match = re.search(r"(\d+(?:[.,]\d+)?)\s*kg\b", q)
    creat_mg_match = re.search(r"(\d+(?:[.,]\d+)?)\s*mg\s*/\s*dl\b", q)
    creat_umol_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:µmol|umol|mcmol)\s*/\s*l\b", q)

    if not (age_match and weight_match and (creat_mg_match or creat_umol_match)):
        return None

    if any(w in q for w in ("femme", "female", "woman", "patiente")):
        sex = "female"
    elif any(w in q for w in ("homme", "male", "man", "patient")):
        sex = "male"
    else:
        return None

    age = float(age_match.group(1).replace(",", "."))
    weight_kg = float(weight_match.group(1).replace(",", "."))
    if creat_mg_match:
        creatinine_mg_dl = float(creat_mg_match.group(1).replace(",", "."))
    else:
        umol = float(creat_umol_match.group(1).replace(",", "."))
        creatinine_mg_dl = round(umol / 88.4, 4)

    return {
        "age": age,
        "weight_kg": weight_kg,
        "sex": sex,
        "creatinine_mg_dl": creatinine_mg_dl,
    }


def _extract_drug_lookup_name(question: str) -> Optional[str]:
    q = question.strip()
    q_lower = q.lower()

    lookup_triggers = (
        "rxnorm",
        "rxcui",
        "lookup",
        "look up",
        "principe actif",
        "active ingredient",
        "brand",
        "marque",
        "générique",
        "generic",
    )
    if not any(t in q_lower for t in lookup_triggers):
        return None

    quoted = re.search(r"[\"«']([A-Za-zÀ-ÿ0-9\- ]{2,40})[\"»']", q)
    if quoted:
        return quoted.group(1).strip()

    # Match uppercase drug/brand tokens (e.g., DOLIPRANE, ADVIL, AUGMENTIN, TYLENOL)
    upper_tokens = re.findall(r"\b([A-Z]{3,}[A-Z0-9\-]*)\b", q)
    stop = {"RXNORM", "RXCUI", "DCI", "ANPP", "BDPM", "FDA"}
    for tok in upper_tokens:
        if tok not in stop:
            return tok

    # Fallback: word after "de", "for", "of", "lookup"
    after_prep = re.search(
        r"(?:lookup|look up|rxnorm|rxcui|de|for|of)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\-]{2,30})",
        q,
        re.IGNORECASE,
    )
    if after_prep:
        return after_prep.group(1).strip()

    return None


def detect_and_run_tools(question: str) -> List[Dict[str, Any]]:
    """Deterministic intent router that runs matching tools and returns trace.tools."""
    traces: List[Dict[str, Any]] = []

    renal_args = _extract_renal_args(question)
    if renal_args is not None:
        _, trace_entry = execute_tool("renal_clearance", renal_args)
        traces.append(trace_entry)

    drug_name = _extract_drug_lookup_name(question)
    if drug_name is not None:
        _, trace_entry = execute_tool("drug_name_lookup", {"name": drug_name})
        traces.append(trace_entry)

    return traces
