"""RxNorm drug name / brand lookup tool with strict 5s timeout and offline fallback."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)

RXNORM_BASE_URL = "https://rxnav.nlm.nih.gov/REST"
DEFAULT_TIMEOUT_SECONDS = 5.0


def _offline_fallback(name: str, error: str) -> Dict[str, Any]:
    return {
        "tool": "drug_name_lookup",
        "query": name,
        "found": False,
        "source": "offline_fallback",
        "matches": [],
        "error": error,
    }


def _extract_rxnorm_matches(payload: Any, limit: int = 5) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError("Malformed RxNorm JSON: root object must be a dict.")

    drug_group = payload.get("drugGroup")
    if drug_group is None:
        return []
    if not isinstance(drug_group, dict):
        raise ValueError("Malformed RxNorm JSON: 'drugGroup' must be a dict.")

    concept_groups = drug_group.get("conceptGroup") or []
    if not isinstance(concept_groups, list):
        raise ValueError("Malformed RxNorm JSON: 'conceptGroup' must be a list.")

    matches: List[Dict[str, Any]] = []
    seen_rxcui: set[str] = set()
    for group in concept_groups:
        if not isinstance(group, dict):
            continue
        tty = group.get("tty")
        props = group.get("conceptProperties") or []
        if not isinstance(props, list):
            continue
        for item in props:
            if not isinstance(item, dict):
                continue
            rxcui = str(item.get("rxcui") or "").strip()
            concept_name = str(item.get("name") or "").strip()
            if not rxcui or not concept_name or rxcui in seen_rxcui:
                continue
            seen_rxcui.add(rxcui)
            matches.append(
                {
                    "rxcui": rxcui,
                    "name": concept_name,
                    "synonym": str(item.get("synonym") or "").strip() or None,
                    "tty": tty,
                }
            )
            if len(matches) >= limit:
                return matches
    return matches


def _extract_approx_matches(payload: Any, limit: int = 5) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError("Malformed RxNorm approximateTerm JSON.")
    approx_group = payload.get("approximateGroup")
    if not isinstance(approx_group, dict):
        return []
    candidates = approx_group.get("candidate") or []
    if not isinstance(candidates, list):
        return []

    matches: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for item in candidates:
        if not isinstance(item, dict):
            continue
        rxcui = str(item.get("rxcui") or "").strip()
        concept_name = str(item.get("name") or "").strip()
        if not rxcui or rxcui in seen:
            continue
        seen.add(rxcui)
        matches.append(
            {
                "rxcui": rxcui,
                "name": concept_name or None,
                "score": item.get("score"),
                "tty": "APPROX",
            }
        )
        if len(matches) >= limit:
            break
    return matches


def drug_name_lookup(
    name: str,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    limit: int = 5,
) -> Dict[str, Any]:
    """Look up a drug or brand name via RxNorm REST API (5s timeout, offline fallback)."""
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("name must be a non-empty string.")

    effective_timeout = min(float(timeout), DEFAULT_TIMEOUT_SECONDS)

    try:
        response = requests.get(
            f"{RXNORM_BASE_URL}/drugs.json",
            params={"name": cleaned},
            timeout=effective_timeout,
        )
        response.raise_for_status()
        payload = response.json()
        matches = _extract_rxnorm_matches(payload, limit=limit)

        if not matches:
            approx_resp = requests.get(
                f"{RXNORM_BASE_URL}/approximateTerm.json",
                params={"term": cleaned, "maxEntries": limit},
                timeout=effective_timeout,
            )
            approx_resp.raise_for_status()
            approx_payload = approx_resp.json()
            matches = _extract_approx_matches(approx_payload, limit=limit)

        return {
            "tool": "drug_name_lookup",
            "query": cleaned,
            "found": len(matches) > 0,
            "source": "rxnorm",
            "matches": matches,
            "error": None,
        }
    except requests.exceptions.Timeout:
        logger.warning("RxNorm lookup timed out after %.1fs for '%s'", effective_timeout, cleaned)
        return _offline_fallback(cleaned, f"RxNorm request timed out after {effective_timeout:.1f}s")
    except requests.exceptions.RequestException as exc:
        logger.warning("RxNorm lookup network/HTTP error for '%s': %s", cleaned, type(exc).__name__)
        return _offline_fallback(cleaned, f"RxNorm unavailable ({type(exc).__name__})")
    except (ValueError, TypeError) as exc:
        logger.warning("RxNorm malformed response for '%s': %s", cleaned, exc)
        return _offline_fallback(cleaned, f"Malformed RxNorm response: {exc}")
