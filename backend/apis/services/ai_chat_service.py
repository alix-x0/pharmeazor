"""Independent AI Chat service connecting directly to Groq (openai/gpt-oss-120b).

This module is completely isolated from the RAG / Qdrant retrieval pipeline.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 4000
MAX_HISTORY_MESSAGES = 20
MAX_HISTORY_CHARS = 24000

SYSTEM_PROMPT = (
    "You are Pharmeazor AI Assistant, a helpful, clear, and responsible conversational assistant "
    "powered by GPT-OSS-120B. Answer concisely in the user's language (English, French, or Arabic). "
    "For medication or health-related questions, provide accurate general educational information, "
    "do not diagnose or prescribe, and encourage consulting a licensed pharmacist or physician for "
    "personal medical decisions. Do not claim to have searched external databases or patient records."
)


class AIChatServiceError(Exception):
    """Structured error raised by the AI chat service."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        error_code: str = "ai_service_error",
        retry_after: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.retry_after = retry_after


def _sanitize_error_text(text: str, api_key: str) -> str:
    """Ensure API keys or bearer tokens are never included in error strings."""
    cleaned = text or ""
    if api_key:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    cleaned = re.sub(r"gsk_[A-Za-z0-9_\-]+", "[REDACTED]", cleaned)
    cleaned = re.sub(r"Bearer\s+[A-Za-z0-9_\-\.]+", "Bearer [REDACTED]", cleaned, flags=re.IGNORECASE)
    return cleaned


def _get_config() -> Dict[str, Any]:
    api_key = (getattr(settings, "GROQ_API_KEY", "") or "").strip()
    base_url = (getattr(settings, "GROQ_BASE_URL", "https://api.groq.com/openai/v1") or "").strip().rstrip("/")
    model = (getattr(settings, "AI_MODEL", "openai/gpt-oss-120b") or "openai/gpt-oss-120b").strip()
    timeout = float(getattr(settings, "AI_REQUEST_TIMEOUT", 60.0))
    max_tokens = int(getattr(settings, "AI_MAX_TOKENS", 1024))
    return {
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "timeout": timeout,
        "max_tokens": max_tokens,
        "fastapi_base": (getattr(settings, "FASTAPI_BASE", "http://localhost:8001") or "http://localhost:8001").strip().rstrip("/"),
    }


def get_ai_status() -> Dict[str, Any]:
    """Return non-sensitive AI configuration metadata."""
    cfg = _get_config()
    return {
        "status": "ok" if cfg["api_key"] else "unconfigured",
        "configured": bool(cfg["api_key"]),
        "model": cfg["model"],
        "provider": "groq",
        "fastapi_base": cfg["fastapi_base"],
        "modes": ["rag", "kg", "llm_only"],
        "rag_modes": ["hybrid", "semantic", "bm25"],
    }


def _normalize_history(history: Optional[List[Dict[str, Any]]]) -> List[Dict[str, str]]:
    """Validate and bound conversation history to recent user/assistant turns."""
    if not history:
        return []

    sanitized: List[Dict[str, str]] = []
    for item in history[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "")).strip().lower()
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        trimmed = content.strip()
        if trimmed:
            sanitized.append({"role": role, "content": trimmed})

    # Keep total character volume bounded from most recent backwards
    bounded: List[Dict[str, str]] = []
    total_chars = 0
    for msg in reversed(sanitized):
        msg_len = len(msg["content"])
        if total_chars + msg_len > MAX_HISTORY_CHARS:
            break
        bounded.append(msg)
        total_chars += msg_len
    bounded.reverse()
    return bounded


def _parse_provider_error(response: requests.Response, api_key: str) -> AIChatServiceError:
    """Map provider HTTP errors to clean, user-safe AIChatServiceError instances."""
    status = response.status_code
    raw_message = ""
    error_code = ""

    try:
        payload = response.json()
        err_obj = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err_obj, dict):
            raw_message = str(err_obj.get("message") or "")
            error_code = str(err_obj.get("code") or err_obj.get("type") or "")
        elif isinstance(payload, dict) and payload.get("detail"):
            raw_message = str(payload.get("detail"))
    except ValueError:
        raw_message = response.text[:300]

    safe_message = _sanitize_error_text(raw_message, api_key)
    lower_msg = safe_message.lower()
    lower_code = error_code.lower()

    if status in (401, 403):
        return AIChatServiceError(
            message="AI provider authentication failed. Please check the server GROQ_API_KEY configuration.",
            status_code=502,
            error_code="ai_auth_error",
        )

    if status == 429:
        retry_after_header = response.headers.get("Retry-After")
        retry_after: Optional[int] = None
        if retry_after_header:
            try:
                retry_after = int(float(retry_after_header))
            except ValueError:
                retry_after = None
        return AIChatServiceError(
            message="AI rate limit exceeded. Please wait a moment and try again.",
            status_code=429,
            error_code="rate_limit_exceeded",
            retry_after=retry_after,
        )

    is_token_error = (
        status == 413
        or "context_length" in lower_code
        or "token" in lower_code
        or "context length" in lower_msg
        or "too many tokens" in lower_msg
        or "request too large" in lower_msg
        or "reduce the length" in lower_msg
        or "max_tokens" in lower_msg
    )
    if is_token_error:
        return AIChatServiceError(
            message="Your message or conversation history exceeds the model's token limit. Please shorten your message or start a new chat.",
            status_code=413 if status == 413 else 400,
            error_code="token_limit_exceeded",
        )

    if status == 400:
        return AIChatServiceError(
            message=safe_message or "Invalid request sent to the AI provider.",
            status_code=400,
            error_code="invalid_provider_request",
        )

    if status == 404:
        return AIChatServiceError(
            message="Configured AI model or endpoint was not found at the provider.",
            status_code=502,
            error_code="ai_model_not_found",
        )

    return AIChatServiceError(
        message="The AI provider returned an unexpected error. Please try again shortly.",
        status_code=502,
        error_code="ai_provider_error",
    )


def generate_ai_chat_reply(
    message: str,
    history: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.4,
    max_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    """Send a chat request to GPT-OSS-120B via Groq and return the generated reply."""
    cfg = _get_config()
    api_key = cfg["api_key"]
    if not api_key:
        raise AIChatServiceError(
            message="AI chat is not configured. Set GROQ_API_KEY in the backend .env file.",
            status_code=503,
            error_code="ai_not_configured",
        )

    cleaned_message = (message or "").strip()
    if not cleaned_message:
        raise AIChatServiceError(
            message="Message cannot be empty.",
            status_code=400,
            error_code="empty_message",
        )
    if len(cleaned_message) > MAX_MESSAGE_LENGTH:
        raise AIChatServiceError(
            message=f"Message exceeds the maximum length of {MAX_MESSAGE_LENGTH} characters.",
            status_code=400,
            error_code="message_too_long",
        )

    normalized_history = _normalize_history(history)
    messages: List[Dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *normalized_history,
        {"role": "user", "content": cleaned_message},
    ]

    effective_max_tokens = max_tokens if max_tokens is not None else cfg["max_tokens"]
    endpoint = f"{cfg['base_url']}/chat/completions"

    try:
        response = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": cfg["model"],
                "messages": messages,
                "temperature": temperature,
                "max_tokens": effective_max_tokens,
            },
            timeout=cfg["timeout"],
        )
    except requests.exceptions.Timeout as exc:
        logger.warning("Groq AI chat request timed out after %.1fs", cfg["timeout"])
        raise AIChatServiceError(
            message="The AI model took too long to respond. Please try again.",
            status_code=504,
            error_code="ai_timeout",
        ) from exc
    except requests.exceptions.RequestException as exc:
        logger.warning("Groq AI chat connection error: %s", type(exc).__name__)
        raise AIChatServiceError(
            message="Could not reach the AI provider. Please check your network connection and try again.",
            status_code=503,
            error_code="ai_provider_unreachable",
        ) from exc

    if not response.ok:
        err = _parse_provider_error(response, api_key)
        logger.warning("Groq AI chat error status=%s code=%s", response.status_code, err.error_code)
        raise err

    try:
        data = response.json()
    except ValueError as exc:
        raise AIChatServiceError(
            message="AI provider returned an invalid response format.",
            status_code=502,
            error_code="invalid_ai_response",
        ) from exc

    choices = data.get("choices") or []
    message_obj = choices[0].get("message", {}) if choices else {}
    reply = (message_obj.get("content") or "").strip()

    if not reply:
        raise AIChatServiceError(
            message="AI provider returned an empty response. Please try again.",
            status_code=502,
            error_code="empty_ai_response",
        )

    return {
        "reply": reply,
        "model": data.get("model") or cfg["model"],
        "usage": data.get("usage") or {},
    }


def _extract_fastapi_detail(response: requests.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict) and payload.get("detail"):
            return str(payload["detail"])
    except ValueError:
        pass
    return (response.text or "").strip()[:300]


def _normalize_sources(raw_sources: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_sources, list):
        return []
    normalized: List[Dict[str, Any]] = []
    for item in raw_sources:
        if isinstance(item, dict):
            normalized.append(item)
        elif isinstance(item, str) and item.strip():
            normalized.append({"source": item.strip()})
    return normalized


def _normalize_ask_mode(mode: str, rag_mode: str) -> tuple[str, str]:
    """Normalize the public ask mode and its RAG retrieval strategy."""
    norm_mode = (mode or "rag").strip().lower()
    norm_rag_mode = (rag_mode or "hybrid").strip().lower()

    if norm_mode in {"rag_hybrid", "rag_semantic", "rag_bm25", "rag_keyword"}:
        norm_rag_mode = norm_mode.split("_", 1)[1]
        norm_mode = "rag"

    if norm_rag_mode == "keyword":
        norm_rag_mode = "bm25"

    return norm_mode, norm_rag_mode


def ask_ai_question(
    message: str,
    mode: str = "rag",
    rag_mode: str = "hybrid",
    top_k: Optional[int] = None,
) -> Dict[str, Any]:
    """Proxy a question to ai_api and return its full trace payload unchanged.

    The grounded RAG endpoint is tried first. If it is unavailable or fails, the
    live KG endpoint (``/ask``) is used as a fallback. ``llm_only`` remains the
    plain baseline and is routed to ``/ask/baseline``. Provider keys are never
    forwarded to the client or included in error messages.
    """
    cfg = _get_config()
    cleaned_message = (message or "").strip()
    if not cleaned_message:
        raise AIChatServiceError(
            message="Message cannot be empty.",
            status_code=400,
            error_code="empty_message",
        )
    if len(cleaned_message) > MAX_MESSAGE_LENGTH:
        raise AIChatServiceError(
            message=f"Message exceeds the maximum length of {MAX_MESSAGE_LENGTH} characters.",
            status_code=400,
            error_code="message_too_long",
        )

    fastapi_base = cfg["fastapi_base"]
    norm_mode, norm_rag_mode = _normalize_ask_mode(mode, rag_mode)

    question_payload: Dict[str, Any] = {"question": cleaned_message}
    attempts: List[tuple[str, Dict[str, Any]]] = []

    if norm_mode == "rag":
        if norm_rag_mode not in {"hybrid", "semantic", "bm25"}:
            raise AIChatServiceError(
                message=f"Unsupported RAG retrieval mode '{rag_mode}'. Choose hybrid, semantic, or bm25.",
                status_code=400,
                error_code="invalid_rag_mode",
            )
        rag_payload: Dict[str, Any] = {**question_payload, "mode": norm_rag_mode}
        if top_k is not None:
            rag_payload["top_k"] = top_k
        attempts.append((f"{fastapi_base}/rag/ask", rag_payload))
        attempts.append((f"{fastapi_base}/ask", dict(question_payload)))
    elif norm_mode == "kg":
        attempts.append((f"{fastapi_base}/ask", dict(question_payload)))
    elif norm_mode == "llm_only":
        attempts.append((f"{fastapi_base}/ask/baseline", dict(question_payload)))
    else:
        raise AIChatServiceError(
            message=f"Unsupported AI mode '{mode}'. Choose rag, kg, or llm_only.",
            status_code=400,
            error_code="invalid_ai_mode",
        )

    last_error: Optional[AIChatServiceError] = None
    for endpoint, request_payload in attempts:
        try:
            response = requests.post(
                endpoint,
                json=request_payload,
                timeout=cfg["timeout"],
            )
        except requests.exceptions.Timeout:
            logger.warning("ai_api ask request timed out (%s) after %.1fs", endpoint, cfg["timeout"])
            if norm_mode == "llm_only" and cfg["api_key"]:
                fallback = generate_ai_chat_reply(message=cleaned_message)
                return {
                    **fallback,
                    "answer": fallback["reply"],
                    "mode": "llm_only",
                    "retrieval_mode": "groq_direct_fallback",
                    "abstained": False,
                    "sources": [],
                    "fallback_used": True,
                }
            last_error = AIChatServiceError(
                message="The AI service took too long to respond. Please try again.",
                status_code=504,
                error_code="ai_timeout",
            )
            continue
        except requests.exceptions.RequestException as exc:
            logger.warning("ai_api ask connection error (%s): %s", endpoint, type(exc).__name__)
            if norm_mode == "llm_only" and cfg["api_key"]:
                fallback = generate_ai_chat_reply(message=cleaned_message)
                return {
                    **fallback,
                    "answer": fallback["reply"],
                    "mode": "llm_only",
                    "retrieval_mode": "groq_direct_fallback",
                    "abstained": False,
                    "sources": [],
                    "fallback_used": True,
                }
            last_error = AIChatServiceError(
                message=f"Cannot connect to ai_api at {fastapi_base}. Make sure FastAPI (port 8001) is running.",
                status_code=503,
                error_code="ai_api_unreachable",
            )
            continue

        if not response.ok:
            detail = _sanitize_error_text(_extract_fastapi_detail(response), cfg["api_key"])
            mapped_status = response.status_code if response.status_code in {400, 404, 422, 429, 503, 504} else 502
            last_error = AIChatServiceError(
                message=detail or f"ai_api returned HTTP {response.status_code}.",
                status_code=mapped_status,
                error_code="ai_api_error",
            )
            logger.warning("ai_api ask error (%s) status=%s", endpoint, response.status_code)
            continue

        try:
            data = response.json()
        except ValueError:
            last_error = AIChatServiceError(
                message="ai_api returned an invalid JSON response.",
                status_code=502,
                error_code="invalid_ai_response",
            )
            continue

        if not isinstance(data, dict):
            last_error = AIChatServiceError(
                message="ai_api returned an unexpected response shape.",
                status_code=502,
                error_code="invalid_ai_response",
            )
            continue

        return data

    raise last_error or AIChatServiceError(
        message=f"Cannot reach ai_api at {fastapi_base}.",
        status_code=503,
        error_code="ai_api_unreachable",
    )


def ask_ai_api_mode(
    message: str,
    mode: str,
    rag_mode: str = "hybrid",
    history: Optional[List[Dict[str, Any]]] = None,
    temperature: float = 0.4,
    max_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    """Route a chat question to one of ai_api's modes: rag (hybrid/semantic/bm25), kg, or llm_only."""
    cleaned_message = (message or "").strip()
    if not cleaned_message:
        raise AIChatServiceError(
            message="Message cannot be empty.",
            status_code=400,
            error_code="empty_message",
        )
    if len(cleaned_message) > MAX_MESSAGE_LENGTH:
        raise AIChatServiceError(
            message=f"Message exceeds the maximum length of {MAX_MESSAGE_LENGTH} characters.",
            status_code=400,
            error_code="message_too_long",
        )

    cfg = _get_config()
    fastapi_base = cfg["fastapi_base"]
    norm_mode = (mode or "llm_only").strip().lower()
    norm_rag_mode = (rag_mode or "hybrid").strip().lower()

    if norm_mode in {"rag_hybrid", "rag_semantic", "rag_bm25", "rag_keyword"}:
        norm_rag_mode = norm_mode.split("_", 1)[1]
        norm_mode = "rag"

    if norm_rag_mode == "keyword":
        norm_rag_mode = "bm25"

    if norm_mode == "llm_only":
        endpoint = f"{fastapi_base}/ask/baseline"
        payload: Dict[str, Any] = {"question": cleaned_message}
        retrieval_mode = "baseline"
    elif norm_mode == "kg":
        endpoint = f"{fastapi_base}/ask"
        payload = {"question": cleaned_message}
        retrieval_mode = "neo4j_kg"
    elif norm_mode == "rag":
        if norm_rag_mode not in {"hybrid", "semantic", "bm25"}:
            raise AIChatServiceError(
                message=f"Unsupported RAG retrieval mode '{rag_mode}'. Choose hybrid, semantic, or bm25.",
                status_code=400,
                error_code="invalid_rag_mode",
            )
        endpoint = f"{fastapi_base}/rag/ask"
        payload = {"question": cleaned_message, "mode": norm_rag_mode}
        retrieval_mode = norm_rag_mode
    else:
        raise AIChatServiceError(
            message=f"Unsupported AI mode '{mode}'. Choose rag, kg, or llm_only.",
            status_code=400,
            error_code="invalid_ai_mode",
        )

    try:
        response = requests.post(
            endpoint,
            json=payload,
            timeout=cfg["timeout"],
        )
    except requests.exceptions.Timeout as exc:
        logger.warning("ai_api request timed out (%s) after %.1fs", endpoint, cfg["timeout"])
        raise AIChatServiceError(
            message="The AI service took too long to respond. Please try again.",
            status_code=504,
            error_code="ai_timeout",
        ) from exc
    except requests.exceptions.RequestException as exc:
        logger.warning("ai_api connection error (%s): %s", endpoint, type(exc).__name__)
        if norm_mode == "llm_only" and cfg["api_key"]:
            fallback = generate_ai_chat_reply(
                message=cleaned_message,
                history=history,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return {
                **fallback,
                "mode": "llm_only",
                "retrieval_mode": "groq_direct_fallback",
                "abstained": False,
                "sources": [],
                "fallback_used": True,
            }
        raise AIChatServiceError(
            message=f"Cannot connect to ai_api at {fastapi_base}. Make sure FastAPI (port 8001) is running.",
            status_code=503,
            error_code="ai_api_unreachable",
        ) from exc

    if not response.ok:
        detail = _extract_fastapi_detail(response)
        mapped_status = response.status_code if response.status_code in {400, 404, 422, 429, 503, 504} else 502
        raise AIChatServiceError(
            message=detail or f"ai_api returned HTTP {response.status_code}.",
            status_code=mapped_status,
            error_code="ai_api_error",
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise AIChatServiceError(
            message="ai_api returned an invalid JSON response.",
            status_code=502,
            error_code="invalid_ai_response",
        ) from exc

    reply = (data.get("answer") or data.get("reply") or "").strip()
    if not reply:
        raise AIChatServiceError(
            message="ai_api returned an empty answer.",
            status_code=502,
            error_code="empty_ai_response",
        )

    return {
        "reply": reply,
        "model": data.get("model") or cfg["model"],
        "mode": norm_mode,
        "retrieval_mode": data.get("mode") or retrieval_mode,
        "abstained": bool(data.get("abstained", False)),
        "sources": _normalize_sources(data.get("sources")),
        "fallback_used": bool(data.get("fallback_used", False)),
        "usage": data.get("usage") or {},
    }
