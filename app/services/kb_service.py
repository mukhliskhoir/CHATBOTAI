import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile, status
from pypdf import PdfReader

from app.core.config import settings
from app.repositories.database import db_connection


ALLOWED_PDF_CONTENT_TYPES = {
    "application/pdf",
    "application/x-pdf",
}


def _rows_to_dicts(cursor) -> list[dict[str, Any]]:
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _row_to_dict(cursor, row) -> dict[str, Any] | None:
    if row is None:
        return None
    columns = [column[0] for column in cursor.description]
    return dict(zip(columns, row))


def _normalize_code(value: str) -> str:
    return re.sub(r"[^A-Z0-9_]+", "_", value.upper().strip()).strip("_")


def list_categories(active_only: bool = False) -> list[dict[str, Any]]:
    sql = """
        SELECT category_id, category_name, category_code, description,
               sort_order, is_active, created_at, updated_at
        FROM rag.kb_categories
    """
    params: list[Any] = []
    if active_only:
        sql += " WHERE is_active = 1"
    sql += " ORDER BY sort_order, category_name"

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return _rows_to_dicts(cursor)


def create_category(payload) -> dict[str, Any]:
    code = _normalize_code(payload.category_code)

    with db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO rag.kb_categories
                    (category_name, category_code, description, sort_order)
                OUTPUT INSERTED.category_id
                VALUES (?, ?, ?, ?)
                """,
                payload.category_name.strip(),
                code,
                payload.description,
                payload.sort_order,
            )
            category_id = cursor.fetchone()[0]
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Kategori gagal dibuat. Pastikan nama/kode unik. Detail: {exc}",
            ) from exc

    return {"category_id": category_id, "message": "Kategori berhasil dibuat."}


def set_category_active(category_id: int, is_active: bool) -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE rag.kb_categories
            SET is_active = ?, updated_at = SYSUTCDATETIME()
            WHERE category_id = ?
            """,
            int(is_active),
            category_id,
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan.")

    return {"category_id": category_id, "is_active": is_active}


def list_sources(active_only: bool = False) -> list[dict[str, Any]]:
    sql = """
        SELECT source_id, source_name, source_type, source_location,
               description, sync_mode, is_active, created_at, updated_at
        FROM rag.kb_sources
    """
    if active_only:
        sql += " WHERE is_active = 1"
    sql += " ORDER BY source_name"

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql)
        return _rows_to_dicts(cursor)


def create_source(payload) -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO rag.kb_sources
                (source_name, source_type, source_location, description, sync_mode)
            OUTPUT INSERTED.source_id
            VALUES (?, ?, ?, ?, ?)
            """,
            payload.source_name.strip(),
            payload.source_type,
            payload.source_location,
            payload.description,
            payload.sync_mode,
        )
        source_id = cursor.fetchone()[0]

    return {"source_id": source_id, "message": "Sumber berhasil dibuat."}


def set_source_active(source_id: int, is_active: bool) -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE rag.kb_sources
            SET is_active = ?, updated_at = SYSUTCDATETIME()
            WHERE source_id = ?
            """,
            int(is_active),
            source_id,
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Sumber tidak ditemukan.")

    return {"source_id": source_id, "is_active": is_active}


def _source_id_by_type(source_type: str) -> int:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1 source_id
            FROM rag.kb_sources
            WHERE source_type = ? AND is_active = 1
            ORDER BY source_id
            """,
            source_type,
        )
        row = cursor.fetchone()

    if not row:
        raise HTTPException(
            status_code=400,
            detail=f"Sumber aktif dengan tipe {source_type} tidak ditemukan.",
        )
    return int(row[0])


def _validate_category(category_id: int) -> None:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT 1 FROM rag.kb_categories WHERE category_id = ? AND is_active = 1",
            category_id,
        )
        if cursor.fetchone() is None:
            raise HTTPException(
                status_code=400,
                detail="Kategori tidak ditemukan atau tidak aktif.",
            )


def create_text_document(payload) -> dict[str, Any]:
    _validate_category(payload.category_id)
    source_id = payload.source_id or _source_id_by_type("MANUAL")

    raw_text = payload.raw_text.strip()
    content_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO rag.kb_documents
                (category_id, source_id, title, raw_text, content_hash,
                 document_status, is_active)
            OUTPUT INSERTED.document_id
            VALUES (?, ?, ?, ?, ?, 'ACTIVE', 1)
            """,
            payload.category_id,
            source_id,
            payload.title.strip(),
            raw_text,
            content_hash,
        )
        document_id = int(cursor.fetchone()[0])

        cursor.execute(
            """
            INSERT INTO rag.kb_ingestion_logs
                (document_id, ingestion_type, status, progress_percent,
                 created_by, created_at)
            VALUES (?, 'MANUAL', 'UPLOADED', 0, 'ADMIN_PORTAL', SYSUTCDATETIME())
            """,
            document_id,
        )

    return {
        "document_id": document_id,
        "message": "Dokumen teks berhasil disimpan dan siap diproses pada fase ingestion.",
    }


def list_documents(
    search: str | None = None,
    category_id: int | None = None,
    is_active: bool | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 500))
    where = ["1=1"]
    params: list[Any] = []

    if search:
        where.append("(d.title LIKE ? OR d.raw_text LIKE ?)")
        pattern = f"%{search}%"
        params.extend([pattern, pattern])

    if category_id is not None:
        where.append("d.category_id = ?")
        params.append(category_id)

    if is_active is not None:
        where.append("d.is_active = ?")
        params.append(int(is_active))

    sql = f"""
        SELECT TOP {limit}
            d.document_id,
            d.title,
            c.category_name,
            s.source_name,
            s.source_type,
            d.original_filename,
            d.source_url,
            d.version_no,
            d.document_status,
            d.is_active,
            d.created_at,
            d.updated_at,
            (
                SELECT COUNT(*)
                FROM rag.kb_chunks ch
                WHERE ch.document_id = d.document_id
            ) AS chunk_count
        FROM rag.kb_documents d
        LEFT JOIN rag.kb_categories c ON c.category_id = d.category_id
        LEFT JOIN rag.kb_sources s ON s.source_id = d.source_id
        WHERE {" AND ".join(where)}
        ORDER BY d.updated_at DESC, d.document_id DESC
    """

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return _rows_to_dicts(cursor)


def get_document(document_id: int) -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                d.document_id,
                d.category_id,
                d.source_id,
                d.title,
                d.raw_text,
                d.original_filename,
                d.source_url,
                d.source_reference,
                d.content_hash,
                d.version_no,
                d.document_status,
                d.published_at,
                d.valid_from,
                d.valid_until,
                d.is_active,
                d.created_at,
                d.updated_at,
                c.category_name,
                s.source_name,
                s.source_type
            FROM rag.kb_documents d
            LEFT JOIN rag.kb_categories c ON c.category_id = d.category_id
            LEFT JOIN rag.kb_sources s ON s.source_id = d.source_id
            WHERE d.document_id = ?
            """,
            document_id,
        )
        result = _row_to_dict(cursor, cursor.fetchone())

    if result is None:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    return result


def set_document_active(document_id: int, is_active: bool) -> dict[str, Any]:
    document_status = "ACTIVE" if is_active else "INACTIVE"

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE rag.kb_documents
            SET is_active = ?,
                document_status = ?,
                updated_at = SYSUTCDATETIME()
            WHERE document_id = ?
            """,
            int(is_active),
            document_status,
            document_id,
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")

        # Sinkronkan chunk yang sudah ada.
        cursor.execute(
            "UPDATE rag.kb_chunks SET is_active = ? WHERE document_id = ?",
            int(is_active),
            document_id,
        )

    return {
        "document_id": document_id,
        "is_active": is_active,
        "document_status": document_status,
    }


def _extract_pdf_text(file_path: Path) -> str:
    try:
        reader = PdfReader(str(file_path))
        pages: list[str] = []
        for page in reader.pages:
            text = page.extract_text() or ""
            if text.strip():
                pages.append(text.strip())
        return "\n\n".join(pages).strip()
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"PDF tidak dapat dibaca: {exc}",
        ) from exc


async def upload_pdf(
    category_id: int,
    title: str,
    file: UploadFile,
) -> dict[str, Any]:
    _validate_category(category_id)

    if not file.filename:
        raise HTTPException(status_code=400, detail="Nama file tidak tersedia.")

    extension = Path(file.filename).suffix.lower()
    if extension != ".pdf":
        raise HTTPException(status_code=415, detail="Hanya file PDF yang diizinkan.")

    if file.content_type and file.content_type not in ALLOWED_PDF_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Content-Type harus PDF.")

    max_bytes = settings.max_upload_mb * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Ukuran PDF maksimal {settings.max_upload_mb} MB.",
        )

    stored_name = f"{uuid.uuid4().hex}.pdf"
    stored_path = settings.upload_path / stored_name
    stored_path.write_bytes(raw_bytes)

    try:
        extracted_text = _extract_pdf_text(stored_path)
        if len(extracted_text.strip()) < 10:
            raise HTTPException(
                status_code=422,
                detail=(
                    "PDF tidak memiliki teks yang cukup untuk diekstrak. "
                    "Kemungkinan PDF hasil scan; OCR belum termasuk Fase 3."
                ),
            )

        source_id = _source_id_by_type("PDF")
        content_hash = hashlib.sha256(extracted_text.encode("utf-8")).hexdigest()
        relative_reference = str(Path(settings.upload_dir) / stored_name)

        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO rag.kb_documents
                    (category_id, source_id, title, raw_text,
                     original_filename, source_reference, content_hash,
                     document_status, is_active)
                OUTPUT INSERTED.document_id
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE', 1)
                """,
                category_id,
                source_id,
                title.strip(),
                extracted_text,
                file.filename,
                relative_reference,
                content_hash,
            )
            document_id = int(cursor.fetchone()[0])

            cursor.execute(
                """
                INSERT INTO rag.kb_ingestion_logs
                    (document_id, ingestion_type, status, progress_percent,
                     created_by, created_at)
                VALUES (?, 'PDF', 'UPLOADED', 0, 'ADMIN_PORTAL', SYSUTCDATETIME())
                """,
                document_id,
            )

        return {
            "document_id": document_id,
            "original_filename": file.filename,
            "stored_file": stored_name,
            "extracted_characters": len(extracted_text),
            "message": "PDF berhasil diunggah dan teks berhasil diekstrak.",
        }
    except Exception:
        if stored_path.exists():
            stored_path.unlink(missing_ok=True)
        raise


def list_ingestions(limit: int = 100) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 500))

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {limit}
                i.ingestion_id,
                i.document_id,
                d.title,
                i.ingestion_type,
                i.status,
                i.progress_percent,
                i.total_chunks,
                i.processed_chunks,
                i.error_message,
                i.started_at,
                i.completed_at,
                i.created_by,
                i.created_at
            FROM rag.kb_ingestion_logs i
            LEFT JOIN rag.kb_documents d ON d.document_id = i.document_id
            ORDER BY i.created_at DESC, i.ingestion_id DESC
            """
        )
        return _rows_to_dicts(cursor)


def dashboard_summary() -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM rag.kb_documents) AS documents_total,
                (SELECT COUNT(*) FROM rag.kb_documents WHERE is_active = 1) AS documents_active,
                (SELECT COUNT(*) FROM rag.kb_chunks) AS chunks_total,
                (SELECT COUNT(*) FROM rag.kb_categories WHERE is_active = 1) AS categories_active,
                (SELECT COUNT(*) FROM rag.kb_sources WHERE is_active = 1) AS sources_active,
                (SELECT COUNT(*) FROM rag.kb_ingestion_logs WHERE status = 'FAILED') AS ingestion_failed,
                (SELECT COUNT(*) FROM rag.kb_ingestion_logs WHERE status IN
                    ('UPLOADED','PROCESSING','EXTRACTING','CHUNKING','EMBEDDING')) AS ingestion_pending
            """
        )
        row = cursor.fetchone()
        return _row_to_dict(cursor, row) or {}
