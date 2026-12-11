import api from "@/api/api";

const API_KEY_PATTERN = /gsk_[A-Za-z0-9_-]+/g;
const BEARER_TOKEN_PATTERN = /Bearer\s+[A-Za-z0-9._-]+/gi;

/** Redact anything that looks like a provider key before showing/returning it. */
function redactSecrets(text) {
  return String(text || "")
    .replace(API_KEY_PATTERN, "[REDACTED]")
    .replace(BEARER_TOKEN_PATTERN, "Bearer [REDACTED]");
}

function normalizeRequestError(err) {
  if (!err?.response) {
    const networkError = new Error(
      "Cannot connect to the Pharmeazor backend server. Make sure the Django backend is running."
    );
    networkError.errorCode = "backend_unreachable";
    return networkError;
  }

  const status = err.response.status;
  const data = err.response.data;
  const backendMessage = redactSecrets(data?.error || data?.detail || data?.message);

  let messageText =
    backendMessage ||
    (status === 429
      ? "Rate limit reached. Please wait a moment before sending another message."
      : status === 413
        ? "This conversation exceeded the token limit. Please start a new chat."
        : status === 504
          ? "The AI model timed out. Please try again."
          : "Unable to get a response from the AI assistant. Please try again.");

  if (status === 429 && data?.retry_after) {
    messageText = `${messageText} (Retry in ~${data.retry_after}s)`;
  }

  const normalizedError = new Error(messageText);
  normalizedError.status = status;
  normalizedError.errorCode = data?.error_code || "request_failed";
  return normalizedError;
}

/**
 * Ask the grounded RAG/KG endpoint. The backend proxies ai_api and returns the
 * complete trace payload: sources, versions, facts, chains, rules, conflicts,
 * numeric verification and counters. No API key ever reaches the browser.
 */
export async function askAIQuestion({
  message,
  mode = "rag",
  ragMode = "hybrid",
  topK,
}) {
  const payload = { message, mode };

  if (mode === "rag" && ragMode) {
    payload.rag_mode = ragMode;
  }

  if (typeof topK === "number") {
    payload.top_k = topK;
  }

  try {
    const response = await api.post("/ai/ask/", payload);
    return response.data;
  } catch (err) {
    throw normalizeRequestError(err);
  }
}

/**
 * Send a chat message and conversation history to the plain GPT-OSS-120B
 * baseline endpoint. Never connects directly to the AI provider.
 */
export async function sendAIChatMessage({
  message,
  history = [],
  temperature = 0.4,
  maxTokens,
  mode = "rag",
  ragMode = "hybrid",
}) {
  const payload = {
    message,
    history: history.map(({ role, content }) => ({ role, content })),
    temperature,
    mode,
  };

  if (mode === "rag" && ragMode) {
    payload.rag_mode = ragMode;
  }

  if (typeof maxTokens === "number") {
    payload.max_tokens = maxTokens;
  }

  try {
    const response = await api.post("/ai/chat/", payload);
    return response.data;
  } catch (err) {
    throw normalizeRequestError(err);
  }
}

export async function fetchAIHealth() {
  const response = await api.get("/ai/health/");
  return response.data;
}
