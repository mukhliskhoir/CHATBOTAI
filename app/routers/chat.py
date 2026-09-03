from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.schemas.admin_kb import ChatRequest
from app.services.audit_service import write_chat_audit
from app.services.guardrail_service import validate_chat_message
from app.services.rag_service import answer_question
from app.services.rate_limit_service import rate_limiter


router = APIRouter(
    prefix="/api",
    tags=["Chatbot"],
)


def _client_ip(request: Request) -> str:
    if request.client:
        return request.client.host
    return "unknown"


@router.post("/chat")
def chat(payload: ChatRequest, request: Request):
    client_ip = _client_ip(request)

    # Rate limiting harus terjadi sebelum pemanggilan embedding / gateway AI.
    rate_limiter.check(client_ip)

    guardrail = validate_chat_message(
        payload.message,
        max_length=settings.chat_max_message_length,
    )

    if not guardrail.is_allowed:
        write_chat_audit(
            client_ip=client_ip,
            message=payload.message,
            message_preview=guardrail.safe_preview,
            intent="SENSITIVE_INPUT" if guardrail.is_sensitive else "INVALID_INPUT",
            retrieval_status="BLOCKED_BY_GUARDRAIL",
            source_count=0,
            is_sensitive_input=guardrail.is_sensitive,
            response_status="BLOCKED",
            error_code="SENSITIVE_INPUT" if guardrail.is_sensitive else "INVALID_INPUT",
        )

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "answer": guardrail.reason,
                "sources": [],
                "intent": "SENSITIVE_INPUT" if guardrail.is_sensitive else "INVALID_INPUT",
                "retrieval_status": "BLOCKED_BY_GUARDRAIL",
                "retrieved_chunks": 0,
            },
        )

    try:
        result = answer_question(payload.message)

        write_chat_audit(
            client_ip=client_ip,
            message=payload.message,
            message_preview=guardrail.safe_preview,
            intent=result.get("intent"),
            retrieval_status=result.get("retrieval_status"),
            source_count=len(result.get("sources", [])),
            is_sensitive_input=False,
            response_status="SUCCESS",
        )

        return result

    except Exception:
        write_chat_audit(
            client_ip=client_ip,
            message=payload.message,
            message_preview=guardrail.safe_preview,
            intent=None,
            retrieval_status="ERROR",
            source_count=0,
            is_sensitive_input=False,
            response_status="ERROR",
            error_code="CHAT_PROCESSING_ERROR",
        )
        raise
