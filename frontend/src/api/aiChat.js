import api from "@/api/api";

/**
 * Send a chat message and conversation history to the backend GPT-OSS-120B endpoint.
 * Never connects directly to the AI provider or touches any API key.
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
    if (!err?.response) {
      const networkError = new Error(
        "Cannot connect to the Pharmeazor backend server. Make sure the Django backend is running."
      );
      networkError.errorCode = "backend_unreachable";
      throw networkError;
    }

    const status = err.response.status;
    const data = err.response.data;
    const backendMessage = data?.error || data?.detail;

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
    throw normalizedError;
  }
}

export async function fetchAIHealth() {
  const response = await api.get("/ai/health/");
  return response.data;
}
