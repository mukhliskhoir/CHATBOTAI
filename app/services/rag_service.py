from typing import Any

from fastapi import HTTPException

from app.core.config import settings
from app.services.chat_service import chat_service
from app.services.prompt_builder import build_messages
from app.services.retrieval_service import search_knowledge_base


NO_CONTEXT_ANSWER = (
    "Maaf, informasi tersebut belum tersedia pada Knowledge Base kami. "
    "Silakan hubungi petugas atau layanan resmi rumah sakit untuk konfirmasi."
)


def _build_sources(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hilangkan sumber duplikat, tetapi pertahankan urutan relevansi."""
    sources: list[dict[str, Any]] = []
    seen: set[tuple[int | None, int | None]] = set()

    for result in results:
        key = (
            result.get("document_id"),
            result.get("chunk_index"),
        )

        if key in seen:
            continue

        seen.add(key)

        sources.append(
            {
                "document_id": result.get("document_id"),
                "document_title": result.get("document_title"),
                "chunk_id": result.get("chunk_id"),
                "chunk_index": result.get("chunk_index"),
                "category_name": result.get("category_name"),
                "source_name": result.get("source_name"),
                "cosine_distance": result.get("cosine_distance"),
                "similarity_score": result.get("similarity_score"),
            }
        )

    return sources


def answer_question(message: str) -> dict[str, Any]:
    """
    RAG pipeline dasar Fase 6.

    1. Query embedding + vector retrieval.
    2. Terapkan threshold cosine distance.
    3. Bila tidak ada context cukup relevan, gunakan fallback aman.
    4. Bila ada, kirim context ke SmartDev.
    """
    question = message.strip()

    if len(question) < 3:
        raise HTTPException(
            status_code=422,
            detail="Pertanyaan minimal terdiri dari 3 karakter.",
        )

    retrieval = search_knowledge_base(
        query=question,
        top_k=settings.rag_top_k,
    )

    all_results = retrieval["results"]

    relevant_results = [
        item
        for item in all_results
        if item["cosine_distance"] <= settings.rag_max_cosine_distance
    ]

    if not relevant_results:
        return {
            "answer": NO_CONTEXT_ANSWER,
            "sources": [],
            "retrieval_status": "NO_RELEVANT_CONTEXT",
            "retrieved_chunks": 0,
        }

    try:
        messages = build_messages(question, relevant_results)
        answer = chat_service.generate_answer(messages)
    except Exception as exc:
        # Jangan tampilkan detail gateway internal kepada pengguna.
        raise HTTPException(
            status_code=503,
            detail=(
                "Layanan chatbot sedang tidak tersedia. "
                "Silakan coba kembali beberapa saat lagi."
            ),
        ) from exc

    return {
        "answer": answer,
        "sources": _build_sources(relevant_results),
        "retrieval_status": "ANSWERED_FROM_KNOWLEDGE_BASE",
        "retrieved_chunks": len(relevant_results),
    }
