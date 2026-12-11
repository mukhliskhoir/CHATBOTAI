import asyncio
import os
from pathlib import Path
from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.schemas.admin_kb import ChatRequest
from app.services.audit_service import write_chat_audit
from app.services.guardrail_service import validate_chat_message
from app.services.hybrid_router import answer_question_hybrid
from app.services.offline_detector import record_failure
from app.services.rag_service import answer_question as _rag_answer, GATEWAY_DOWN_ANSWER
from app.services.rate_limit_service import rate_limiter


router = APIRouter(
    prefix="/api",
    tags=["Chatbot"],
)

_BASE_DIR = Path(__file__).resolve().parent.parent
_DEBUG_LOG = _BASE_DIR / "logs" / "chat_debug.log"

def _ensure_debug_log_path() -> Path:
    try:
        _DEBUG_LOG.parent.mkdir(parents=True, exist_ok=True)
        return _DEBUG_LOG
    except Exception:
        return _BASE_DIR / "chat_debug.log"


def _client_ip(request: Request) -> str:
    if request.client:
        return request.client.host
    return "unknown"



@router.post("/chat")
async def chat(payload: ChatRequest, request: Request):
    client_ip = _client_ip(request)

    # ---------- LAYER 0 API OVERRIDE: VAKSIN / POLIO / MENINGITIS ----------
    import re
    if re.search(r"\b(vaksin|polio|meningitis)\b", payload.message, re.I):
        vaccine_answer = (
            "Yth. Bapak/Ibu, terima kasih telah menghubungi RSUD Prof. Dr. Margono Soekarjo.\n\n"
            "Mohon maaf, saat ini layanan vaksinasi untuk keperluan pribadi maupun persyaratan perjalanan ke luar negeri, termasuk ibadah Haji dan Umrah, belum tersedia di RSUD Prof. Dr. Margono Soekarjo.\n"
            "Kami mohon maaf atas ketidaknyamanannya dan terima kasih atas perhatian dan pengertian Bapak/Ibu.\n\n"
            "Salam sehat,\n"
            "RSUD Prof. Dr. Margono Soekarjo"
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "answer": vaccine_answer,
                "sources": [],
                "intent": "KNOWLEDGE_BASE",
                "retrieval_status": "DETERMINISTIC",
                "retrieved_chunks": 0,
            },
        )

    debug_path = _ensure_debug_log_path()
    try:
        with open(debug_path, 'a', encoding='utf-8') as f:
            f.write(f"CHAT ENDPOINT HIT: {repr(payload.message)}\n")
    except Exception:
        pass

    # Rate limiting harus terjadi sebelum pemanggilan embedding / gateway AI.
    rate_limiter.check(client_ip)

    guardrail = validate_chat_message(
        payload.message,
        max_length=settings.chat_max_message_length,
    )

    if guardrail.nickname:
        await asyncio.to_thread(
            write_chat_audit,
            client_ip=client_ip,
            message=payload.message,
            message_preview=guardrail.safe_preview,
            intent="NICKNAME",
            retrieval_status="ROUTED",
            source_count=0,
            is_sensitive_input=False,
            response_status="SUCCESS",
            error_code=None,
        )

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "answer": f"Halo, {guardrail.nickname}. Senang berkenalan dengan Anda.",
                "sources": [],
                "intent": "NICKNAME",
                "retrieval_status": "ROUTED",
                "retrieved_chunks": 0,
            },
        )

    if not guardrail.is_allowed:
        await asyncio.to_thread(
            write_chat_audit,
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
        result = await asyncio.wait_for(
            answer_question_hybrid(payload.message, _rag_answer),
            timeout=settings.timeout_total_s,
        )

        await asyncio.to_thread(
            write_chat_audit,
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

    except asyncio.TimeoutError:
        # Deadline total tercapai — layanan gateway kemungkinan lambat/hang.
        # Circuit breaker perlu tahu ini juga, karena task LLM yang dibatalkan
        # oleh wait_for eksternal tidak sempat memanggil record_failure sendiri.
        record_failure(context="TOTAL_TIMEOUT")
        await asyncio.to_thread(
            write_chat_audit,
            client_ip=client_ip,
            message=payload.message,
            message_preview=guardrail.safe_preview,
            intent=None,
            retrieval_status="TIMEOUT",
            source_count=0,
            is_sensitive_input=False,
            response_status="FALLBACK",
            error_code="TOTAL_TIMEOUT",
        )
        return {
            "answer": GATEWAY_DOWN_ANSWER,
            "sources": [],
            "intent": None,
            "retrieval_status": "TIMEOUT",
        }

    except Exception:
        # Semua error (termasuk HTTPException 503 dari answer_question) ditangkap
        # dan dikembalikan sebagai JSON 200 + fallback agar frontend tidak menampilkan
        # pesan "kendala" akibat gagal parse JSON 503.
        record_failure(context="CHAT_PROCESSING_ERROR")
        await asyncio.to_thread(
            write_chat_audit,
            client_ip=client_ip,
            message=payload.message,
            message_preview=guardrail.safe_preview,
            intent=None,
            retrieval_status="ERROR",
            source_count=0,
            is_sensitive_input=False,
            response_status="FALLBACK",
            error_code="CHAT_PROCESSING_ERROR",
        )
        return {
            "answer": GATEWAY_DOWN_ANSWER,
            "sources": [],
            "intent": None,
            "retrieval_status": "ERROR",
        }


@router.get("/health")
def chat_health():
    return {"status": "ok", "endpoint": "/api/chat"}
