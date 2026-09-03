from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.schemas.admin_kb import (
    ActiveUpdate,
    CategoryCreate,
    RetrievalSearchRequest,
    SourceCreate,
    TextDocumentCreate,
)
from app.services.auth_service import require_admin
from app.services import ingestion_service, kb_service, retrieval_service


router = APIRouter(
    prefix="/api/admin",
    tags=["Admin Knowledge Base"],
    dependencies=[Depends(require_admin)],
)


@router.get("/dashboard")
def dashboard():
    return kb_service.dashboard_summary()


@router.get("/categories")
def categories(active_only: bool = False):
    return kb_service.list_categories(active_only=active_only)


@router.post("/categories", status_code=201)
def create_category(payload: CategoryCreate):
    return kb_service.create_category(payload)


@router.patch("/categories/{category_id}/active")
def category_active(category_id: int, payload: ActiveUpdate):
    return kb_service.set_category_active(category_id, payload.is_active)


@router.get("/sources")
def sources(active_only: bool = False):
    return kb_service.list_sources(active_only=active_only)


@router.post("/sources", status_code=201)
def create_source(payload: SourceCreate):
    return kb_service.create_source(payload)


@router.patch("/sources/{source_id}/active")
def source_active(source_id: int, payload: ActiveUpdate):
    return kb_service.set_source_active(source_id, payload.is_active)


@router.get("/documents")
def documents(
    search: str | None = None,
    category_id: int | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    return kb_service.list_documents(
        search=search,
        category_id=category_id,
        is_active=is_active,
        limit=limit,
    )


@router.get("/documents/{document_id}")
def document_detail(document_id: int):
    return kb_service.get_document(document_id)


@router.post("/documents/text", status_code=201)
def add_text_document(payload: TextDocumentCreate):
    return kb_service.create_text_document(payload)


@router.post("/documents/upload-pdf", status_code=201)
async def add_pdf_document(
    category_id: int = Form(...),
    title: str = Form(..., min_length=3, max_length=255),
    file: UploadFile = File(...),
):
    return await kb_service.upload_pdf(
        category_id=category_id,
        title=title,
        file=file,
    )


@router.patch("/documents/{document_id}/active")
def document_active(document_id: int, payload: ActiveUpdate):
    return kb_service.set_document_active(document_id, payload.is_active)


@router.get("/ingestions")
def ingestions(limit: int = Query(default=100, ge=1, le=500)):
    return kb_service.list_ingestions(limit=limit)


# =========================
# FASE 4 — Ingestion
# =========================
@router.post("/documents/{document_id}/ingest")
def ingest_document(document_id: int):
    return ingestion_service.ingest_document(
        document_id=document_id,
        reingest=False,
    )


@router.post("/documents/{document_id}/reingest")
def reingest_document(document_id: int):
    return ingestion_service.ingest_document(
        document_id=document_id,
        reingest=True,
    )


@router.get("/documents/{document_id}/ingestion-status")
def ingestion_status(document_id: int):
    return ingestion_service.get_latest_ingestion_status(document_id)


# =========================
# FASE 5 — Retrieval
# =========================
@router.post("/retrieval/search")
def retrieval_search(payload: RetrievalSearchRequest):
    """
    Test semantic/vector search pada Knowledge Base aktif.

    Endpoint ini belum menghasilkan jawaban AI.
    Hasil chunk relevan akan digunakan oleh Fase 6 RAG Chat Backend.
    """
    return retrieval_service.search_knowledge_base(
        query=payload.query,
        top_k=payload.top_k,
    )
