"""Controller views for the independent GPT-OSS-120B AI chat endpoint."""

from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .services.ai_chat_service import (
    MAX_HISTORY_MESSAGES,
    MAX_MESSAGE_LENGTH,
    AIChatServiceError,
    ask_ai_api_mode,
    ask_ai_question,
    generate_ai_chat_reply,
    get_ai_status,
)


class ChatHistoryItemSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(allow_blank=False, trim_whitespace=True)


class AIChatRequestSerializer(serializers.Serializer):
    message = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        max_length=MAX_MESSAGE_LENGTH,
    )
    history = ChatHistoryItemSerializer(many=True, required=False, default=list)
    temperature = serializers.FloatField(required=False, min_value=0.0, max_value=2.0, default=0.4)
    max_tokens = serializers.IntegerField(required=False, min_value=1, max_value=4096)
    mode = serializers.ChoiceField(
        choices=["llm_only", "rag", "kg", "rag_hybrid", "rag_semantic", "rag_bm25", "rag_keyword"],
        required=False,
        allow_null=True,
        default=None,
    )
    rag_mode = serializers.ChoiceField(
        choices=["hybrid", "semantic", "bm25", "keyword"],
        required=False,
        default="hybrid",
    )

    def validate_history(self, value):
        if len(value) > MAX_HISTORY_MESSAGES:
            return value[-MAX_HISTORY_MESSAGES:]
        return value


class AIAskRequestSerializer(serializers.Serializer):
    """Accepts either ``message`` or ``question`` for the trace-aware endpoint."""

    message = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        max_length=MAX_MESSAGE_LENGTH,
    )
    question = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        max_length=MAX_MESSAGE_LENGTH,
    )
    query = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        max_length=MAX_MESSAGE_LENGTH,
    )
    mode = serializers.ChoiceField(
        choices=["rag", "kg", "llm_only", "rag_hybrid", "rag_semantic", "rag_bm25", "rag_keyword"],
        required=False,
        default="rag",
    )
    rag_mode = serializers.ChoiceField(
        choices=["hybrid", "semantic", "bm25", "keyword"],
        required=False,
        default="hybrid",
    )
    top_k = serializers.IntegerField(required=False, min_value=1, max_value=50)

    def validate(self, attrs):
        text = (attrs.get("message") or attrs.get("question") or attrs.get("query") or "").strip()
        if not text:
            raise serializers.ValidationError({"message": "This field is required."})
        attrs["message"] = text
        attrs.pop("question", None)
        attrs.pop("query", None)
        return attrs


@api_view(["GET"])
@permission_classes([AllowAny])
def ai_health(request):
    """Report AI chat configuration status without exposing secrets."""
    return Response(get_ai_status(), status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([AllowAny])
def ai_ask(request):
    """Proxy to ai_api's grounded endpoints and return the full trace payload."""
    serializer = AIAskRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                "error": "Invalid request payload.",
                "error_code": "validation_error",
                "details": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    validated = serializer.validated_data
    try:
        result = ask_ai_question(
            message=validated["message"],
            mode=validated.get("mode", "rag"),
            rag_mode=validated.get("rag_mode", "hybrid"),
            top_k=validated.get("top_k"),
        )
        return Response(result, status=status.HTTP_200_OK)
    except AIChatServiceError as exc:
        payload = {
            "error": exc.message,
            "error_code": exc.error_code,
        }
        if exc.retry_after is not None:
            payload["retry_after"] = exc.retry_after
        return Response(payload, status=exc.status_code)


@api_view(["POST"])
@permission_classes([AllowAny])
def ai_chat(request):
    """Handle direct conversational requests to GPT-OSS-120B via Groq."""
    serializer = AIChatRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {
                "error": "Invalid request payload.",
                "error_code": "validation_error",
                "details": serializer.errors,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    validated = serializer.validated_data
    try:
        selected_mode = validated.get("mode")
        if selected_mode:
            result = ask_ai_api_mode(
                message=validated["message"],
                mode=selected_mode,
                rag_mode=validated.get("rag_mode", "hybrid"),
                history=validated.get("history"),
                temperature=validated.get("temperature", 0.4),
                max_tokens=validated.get("max_tokens"),
            )
        else:
            result = generate_ai_chat_reply(
                message=validated["message"],
                history=validated.get("history"),
                temperature=validated.get("temperature", 0.4),
                max_tokens=validated.get("max_tokens"),
            )
        return Response(result, status=status.HTTP_200_OK)
    except AIChatServiceError as exc:
        payload = {
            "error": exc.message,
            "error_code": exc.error_code,
        }
        if exc.retry_after is not None:
            payload["retry_after"] = exc.retry_after
        return Response(payload, status=exc.status_code)
