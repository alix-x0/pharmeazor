"""
Pharmeazor Augmentation Package
===============================
Connects Retrieval engines (BM25 keyword, BGE-M3/Qdrant semantic, RRF hybrid)
to Groq's openai/gpt-oss-120b model under strict clinical grounding and
abstention rules.
"""

from ai_api.Augmentation.llm_client import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    GroqOSSClient,
    LLMConfig,
    LLMResponse,
)
from ai_api.Augmentation.rag_pipeline import (
    CANONICAL_MODES,
    MODE_ALIASES,
    AugmentedRAG,
    RAGAnswer,
    SearchEngineRAG,
    normalize_mode,
)
from ai_api.Augmentation.rules import (
    ABSTENTION_MESSAGES,
    DEFAULT_SYSTEM_HEADER,
    PHARMEAZOR_SYSTEM_RULES,
    build_rag_messages,
    build_system_prompt,
    detect_language,
    format_context,
    format_hit_context,
    get_abstention_message,
    is_abstention_response,
)

__all__ = [
    "ABSTENTION_MESSAGES",
    "AugmentedRAG",
    "CANONICAL_MODES",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "DEFAULT_SYSTEM_HEADER",
    "GroqOSSClient",
    "LLMConfig",
    "LLMResponse",
    "MODE_ALIASES",
    "PHARMEAZOR_SYSTEM_RULES",
    "RAGAnswer",
    "SearchEngineRAG",
    "build_rag_messages",
    "build_system_prompt",
    "detect_language",
    "format_context",
    "format_hit_context",
    "get_abstention_message",
    "is_abstention_response",
    "normalize_mode",
]
