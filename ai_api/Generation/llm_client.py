"""
LLM client in Generation connecting Pharmeazor to Groq's openai/gpt-oss-120b model.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

try:
    from openai import OpenAI, OpenAIError
except ImportError:  # pragma: no cover - optional when running with injected/mocked client or groq SDK
    OpenAI = None  # type: ignore[assignment]
    OpenAIError = Exception  # type: ignore[assignment,misc]

try:
    from groq import Groq, GroqError
except ImportError:  # pragma: no cover - optional when openai SDK is installed
    Groq = None  # type: ignore[assignment]
    GroqError = Exception  # type: ignore[assignment,misc]

try:
    from dotenv import dotenv_values
except ImportError:  # pragma: no cover - fallback when python-dotenv is absent
    dotenv_values = None

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"

_GENERATION_DIR = Path(__file__).resolve().parent
_DEFAULT_ENV_PATHS: tuple[Path, ...] = (
    _GENERATION_DIR.parents[0] / ".env",  # pharmeazor/ai_api/.env
    _GENERATION_DIR.parents[1] / ".env",  # pharmeazor/.env
)


def _parse_env_file(path: Path) -> Dict[str, str]:
    """Read key=value pairs from a .env file without mutating os.environ."""
    if not path.is_file():
        return {}

    if dotenv_values is not None:
        raw = dotenv_values(path)
        return {str(k): str(v) for k, v in raw.items() if k and v is not None}

    parsed: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            parsed[key] = value
    return parsed


def _load_env_mapping(env_files: Optional[Iterable[Path]] = None) -> Dict[str, str]:
    """Merge .env files and os.environ (os.environ takes precedence)."""
    merged: Dict[str, str] = {}
    paths = list(env_files) if env_files is not None else list(_DEFAULT_ENV_PATHS)
    # Load lower-priority files first so ai_api/.env overrides pharmeazor/.env if both exist.
    for path in reversed(paths):
        merged.update(_parse_env_file(Path(path)))
    for key, value in os.environ.items():
        if value:
            merged[key] = value
    return merged


def _first_non_empty(mapping: Dict[str, str], keys: Sequence[str]) -> Optional[str]:
    for key in keys:
        value = mapping.get(key)
        if value and value.strip():
            return value.strip()
    return None


@dataclass
class LLMConfig:
    """Configuration for connecting to Groq's OpenAI-compatible chat endpoint."""

    api_key: Optional[str] = field(default=None, repr=False)
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    temperature: float = 0.0
    max_tokens: Optional[int] = None
    timeout: float = 30.0

    @classmethod
    def from_env(
        cls,
        env_file: Optional[Path | str] = None,
        *,
        temperature: float = 0.0,
        max_tokens: Optional[int] = None,
        timeout: float = 30.0,
    ) -> "LLMConfig":
        """Load API key, base URL, and model from environment variables or project .env files."""
        env_files = [Path(env_file)] if env_file is not None else list(_DEFAULT_ENV_PATHS)
        env = _load_env_mapping(env_files)

        api_key = _first_non_empty(env, ("GROQ_API_KEY", "api_key_qroq", "OPENAI_API_KEY"))
        base_url = _first_non_empty(env, ("GROQ_BASE_URL",)) or DEFAULT_BASE_URL
        model = _first_non_empty(env, ("GROQ_MODEL", "AI_MODEL")) or DEFAULT_MODEL

        raw_temp = _first_non_empty(env, ("AI_TEMPERATURE",))
        resolved_temp = float(raw_temp) if raw_temp is not None else temperature

        raw_max_tokens = _first_non_empty(env, ("AI_MAX_TOKENS",))
        resolved_max_tokens = int(raw_max_tokens) if raw_max_tokens is not None else max_tokens

        raw_timeout = _first_non_empty(env, ("AI_TIMEOUT",))
        resolved_timeout = float(raw_timeout) if raw_timeout is not None else timeout

        return cls(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=resolved_temp,
            max_tokens=resolved_max_tokens,
            timeout=resolved_timeout,
        )


@dataclass
class LLMResponse:
    """Structured response returned by GroqOSSClient."""

    content: str
    model: str
    usage: Dict[str, Any] = field(default_factory=dict)
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)


class GroqOSSClient:
    """Client for calling openai/gpt-oss-120b through Groq's OpenAI-compatible API."""

    def __init__(
        self,
        config: Optional[LLMConfig] = None,
        client: Optional[Any] = None,
    ):
        self.config = config or LLMConfig.from_env()
        self._injected_client = client

    def validate(self) -> None:
        """Ensure an API key is available when using the live Groq SDK client."""
        if self._injected_client is None and not self.config.api_key:
            raise ValueError(
                "GROQ_API_KEY is not configured. Set GROQ_API_KEY in "
                "pharmeazor/.env or pharmeazor/ai_api/.env."
            )

    def _call_completion(
        self,
        sdk_client: Any,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: Optional[int],
        tools: Optional[Sequence[Dict[str, Any]]] = None,
        tool_choice: Optional[Any] = None,
    ) -> Any:
        kwargs: Dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if tools:
            kwargs["tools"] = list(tools)
            if tool_choice is not None:
                kwargs["tool_choice"] = tool_choice
        return sdk_client.chat.completions.create(**kwargs)

    def generate(
        self,
        messages: Sequence[Dict[str, str]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[Sequence[Dict[str, Any]]] = None,
        tool_choice: Optional[Any] = None,
    ) -> LLMResponse:
        """Send chat messages to openai/gpt-oss-120b and return the generated response."""
        message_list = list(messages)
        if not message_list:
            raise ValueError("Messages cannot be empty.")

        self.validate()
        resolved_temp = self.config.temperature if temperature is None else temperature
        resolved_max_tokens = self.config.max_tokens if max_tokens is None else max_tokens

        try:
            if self._injected_client is not None:
                response = self._call_completion(
                    self._injected_client,
                    message_list,
                    resolved_temp,
                    resolved_max_tokens,
                    tools=tools,
                    tool_choice=tool_choice,
                )
            else:
                if OpenAI is not None:
                    with OpenAI(
                        api_key=self.config.api_key,
                        base_url=self.config.base_url,
                        timeout=self.config.timeout,
                    ) as sdk_client:
                        response = self._call_completion(
                            sdk_client,
                            message_list,
                            resolved_temp,
                            resolved_max_tokens,
                            tools=tools,
                            tool_choice=tool_choice,
                        )
                elif Groq is not None:
                    groq_base = (self.config.base_url or "https://api.groq.com").rstrip("/")
                    if groq_base.endswith("/openai/v1"):
                        groq_base = groq_base[: -len("/openai/v1")]
                    with Groq(
                        api_key=self.config.api_key,
                        base_url=groq_base,
                        timeout=self.config.timeout,
                    ) as sdk_client:
                        response = self._call_completion(
                            sdk_client,
                            message_list,
                            resolved_temp,
                            resolved_max_tokens,
                            tools=tools,
                            tool_choice=tool_choice,
                        )
                else:
                    raise RuntimeError("Neither openai nor groq package is installed. Install ai_api/requirements.txt.")
        except (OpenAIError, GroqError) as exc:
            logger.warning("Groq chat completion failed (%s).", type(exc).__name__)
            raise RuntimeError(
                f"Groq request failed ({type(exc).__name__}). "
                "Check GROQ_API_KEY, model name, and network availability."
            ) from exc

        choices = getattr(response, "choices", None) or []
        message_obj = choices[0].message if choices else None
        content = getattr(message_obj, "content", None) if message_obj is not None else None
        raw_tool_calls = getattr(message_obj, "tool_calls", None) or []
        tool_calls: List[Dict[str, Any]] = []
        for tc in raw_tool_calls:
            fn_obj = getattr(tc, "function", None)
            tool_calls.append(
                {
                    "id": getattr(tc, "id", None),
                    "type": getattr(tc, "type", "function"),
                    "name": getattr(fn_obj, "name", None) if fn_obj is not None else None,
                    "arguments": getattr(fn_obj, "arguments", None) if fn_obj is not None else None,
                }
            )

        if (not content or not str(content).strip()) and not tool_calls:
            raise RuntimeError("Groq returned an empty response.")

        usage_obj = getattr(response, "usage", None)
        usage: Dict[str, Any] = {}
        if usage_obj is not None:
            usage = {
                "prompt_tokens": getattr(usage_obj, "prompt_tokens", None),
                "completion_tokens": getattr(usage_obj, "completion_tokens", None),
                "total_tokens": getattr(usage_obj, "total_tokens", None),
            }

        model_name = getattr(response, "model", None) or self.config.model
        return LLMResponse(
            content=str(content).strip() if content else "",
            model=str(model_name),
            usage=usage,
            tool_calls=tool_calls,
        )
