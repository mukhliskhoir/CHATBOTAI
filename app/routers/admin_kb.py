import asyncio
import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse

from app.schemas.admin_kb import (
    ActiveUpdate,
    CategoryCreate,
    RetrievalSearchRequest,
    SourceCreate,
    TextDocumentCreate,
)
from app.services.auth_service import require_admin
from app.services import kb_service, retrieval_service
from app.services.ingestion_service import ingestion_service


def require_admin_session(request: Request) -> str:
    """Gerbang auth untuk seluruh /api/admin/*.

    Memakai SESI ADMIN yang sama dengan halaman /admin (cookie login), bukan
    HTTP Basic — supaya admin.js tidak kena popup kredensial browser.
    Sesi tak valid -> 401, dan admin.js sudah punya handler 401 yang
    mengembalikan user ke /admin/login.
    """
    if not request.session.get("admin_authenticated"):
        raise HTTPException(
            status_code=401,
            detail="Anda harus login admin terlebih dahulu.",
        )
    return request.session.get("admin_username", "admin")


router = APIRouter(
    prefix="/api/admin",
    tags=["Admin Knowledge Base"],
    dependencies=[Depends(require_admin_session)],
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


@router.post("/sources/{source_id}/sync")
async def sync_source(source_id: int):
    """Ambil konten dari URL sumber WEBSITE, buat/update dokumen, auto-ingest.

    Blocking (HTTP fetch + embedding gateway) dijalankan di thread terpisah
    agar event loop server tetap responsif.
    """
    from app.services.website_sync_service import sync_website_source, WebsiteSyncError

    try:
        return await asyncio.to_thread(sync_website_source, source_id)
    except WebsiteSyncError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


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
    result = kb_service.create_text_document(payload)
    # Ingest otomatis: chunking + embedding + simpan kb_chunks.
    # Endpoint sync berjalan di threadpool, jadi pemanggilan langsung aman.
    try:
        ingestion = ingestion_service.ingest_document(
            document_id=result["document_id"],
            reingest=False,
        )
        result["ingestion"] = ingestion
        result["message"] = "Dokumen teks berhasil disimpan dan otomatis di-ingest (siap dipakai chatbot)."
    except Exception as exc:
        # Dokumen tetap tersimpan; admin bisa klik Ingest manual untuk retry.
        result["ingestion"] = {"status": "FAILED", "error": str(exc)[:300]}
        result["message"] = "Dokumen tersimpan, namun ingestion otomatis gagal. Silakan klik Ingest untuk mencoba lagi."
    return result


@router.post("/documents/upload-pdf", status_code=201)
async def add_pdf_document(
    category_id: int = Form(...),
    title: str = Form(..., min_length=3, max_length=255),
    file: UploadFile = File(...),
):
    result = await kb_service.upload_pdf(
        category_id=category_id,
        title=title,
        file=file,
    )
    # Ingest otomatis (di thread terpisah karena endpoint async —
    # panggilan blocking ke gateway embedding tidak boleh memblokir event loop).
    try:
        ingestion = await asyncio.to_thread(
            ingestion_service.ingest_document,
            result["document_id"],
            False,
        )
        result["ingestion"] = ingestion
        result["message"] = "PDF berhasil diunggah, teks diekstrak, dan otomatis di-ingest (siap dipakai chatbot)."
    except Exception as exc:
        result["ingestion"] = {"status": "FAILED", "error": str(exc)[:300]}
        result["message"] = "PDF tersimpan, namun ingestion otomatis gagal. Silakan klik Ingest untuk mencoba lagi."
    return result


@router.get("/faq/template")
def faq_template():
    from app.services.faq_import_service import create_template
    return StreamingResponse(
        io.BytesIO(create_template()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=Template_FAQ_RSMS.xlsx"},
    )


@router.post("/faq/preview")
async def faq_preview(file: UploadFile = File(...)):
    from app.services.faq_import_service import FaqImportError, parse_faq_workbook
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="File harus berformat .xlsx.")
    try:
        content = await file.read()
        result = await asyncio.to_thread(parse_faq_workbook, content)
        result["rows"] = result["rows"][:100]
        return result
    except FaqImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/faq/import", status_code=201)
async def faq_import(
    title: str = Form(..., min_length=3, max_length=255),
    file: UploadFile = File(...),
):
    from app.services.faq_import_service import FaqImportError, import_faq_workbook
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="File harus berformat .xlsx.")
    try:
        content = await file.read()
        return await asyncio.to_thread(import_faq_workbook, content, file.filename, title)
    except FaqImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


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
