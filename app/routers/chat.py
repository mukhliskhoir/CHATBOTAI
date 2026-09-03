from fastapi import APIRouter

from app.schemas.admin_kb import ChatRequest
from app.services import rag_service


router = APIRouter(
    prefix="/api",
    tags=["Chatbot"],
)


@router.post("/chat")
def chat(payload: ChatRequest):
    """
    Endpoint RAG Chat Fase 6.

    Endpoint ini belum memakai rate limit dan audit logging;
    fitur tersebut akan diperkuat pada Fase 9.
    """
    return rag_service.answer_question(payload.message)
