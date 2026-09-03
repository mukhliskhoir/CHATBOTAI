import json
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from app.core.config import settings
from app.repositories.database import db_connection
from app.services.chunking_service import TextChunk, chunk_text
from app.services.embedding_service import embedding_service
from app.services.text_normalizer import normalize_text


def _row_to_dict(cursor, row) -> dict[str, Any] | None:
    if row is None:
        return None
    columns = [column[0] for column in cursor.description]
    return dict(zip(columns, row))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_document(document_id: int) -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT
                document_id,
                title,
                raw_text,
                is_active,
                document_status
            FROM rag.kb_documents
            WHERE document_id = ?
            """,
            document_id,
        )
        document = _row_to_dict(cursor, cursor.fetchone())

    if document is None:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")

    if not document["is_active"]:
        raise HTTPException(
            status_code=409,
            detail="Dokumen tidak aktif dan tidak dapat diproses ingestion.",
        )

    return document


def _create_ingestion_log(document_id: int, reingest: bool) -> int:
    ingestion_type = "REINGEST" if reingest else "INGEST"

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO rag.kb_ingestion_logs (
                document_id,
                ingestion_type,
                status,
                progress_percent,
                total_chunks,
                processed_chunks,
                started_at,
                created_by,
                created_at
            )
            OUTPUT INSERTED.ingestion_id
            VALUES (?, ?, 'PROCESSING', 0, 0, 0, SYSUTCDATETIME(), 'ADMIN_PORTAL', SYSUTCDATETIME())
            """,
            document_id,
            ingestion_type,
        )
        return int(cursor.fetchone()[0])


def _update_ingestion_progress(
    ingestion_id: int,
    total_chunks: int,
    processed_chunks: int,
) -> None:
    progress = 0 if total_chunks == 0 else int((processed_chunks / total_chunks) * 100)
    progress = max(0, min(progress, 99))

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE rag.kb_ingestion_logs
            SET status = 'PROCESSING',
                total_chunks = ?,
                processed_chunks = ?,
                progress_percent = ?,
                error_message = NULL
            WHERE ingestion_id = ?
            """,
            total_chunks,
            processed_chunks,
            progress,
            ingestion_id,
        )


def _mark_ingestion_failed(ingestion_id: int, error_message: str) -> None:
    safe_error = error_message[:4000]

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE rag.kb_ingestion_logs
            SET status = 'FAILED',
                error_message = ?,
                completed_at = SYSUTCDATETIME()
            WHERE ingestion_id = ?
            """,
            safe_error,
            ingestion_id,
        )


def _embed_chunks(chunks: list[TextChunk], ingestion_id: int) -> list[list[float]]:
    all_embeddings: list[list[float]] = []
    total = len(chunks)
    batch_size = settings.embedding_batch_size

    for start in range(0, total, batch_size):
        batch = chunks[start:start + batch_size]
        texts = [item.text for item in batch]

        embeddings = embedding_service.create_embeddings(texts)
        all_embeddings.extend(embeddings)

        _update_ingestion_progress(
            ingestion_id=ingestion_id,
            total_chunks=total,
            processed_chunks=min(start + len(batch), total),
        )

    if len(all_embeddings) != total:
        raise RuntimeError(
            f"Jumlah embedding tidak lengkap. Chunk={total}, embedding={len(all_embeddings)}."
        )

    return all_embeddings


def _save_chunks_transactionally(
    document_id: int,
    chunks: list[TextChunk],
    embeddings: list[list[float]],
    ingestion_id: int,
) -> None:
    """
    Chunk lama hanya dihapus setelah seluruh embedding baru selesai dibuat
    dan tervalidasi. Bila INSERT gagal, db_connection melakukan rollback.
    """
    if len(chunks) != len(embeddings):
        raise RuntimeError("Jumlah chunk dan embedding tidak sama.")

    with db_connection() as conn:
        cursor = conn.cursor()

        # Lock dokumen untuk mengurangi risiko dua ingestion bersamaan.
        cursor.execute(
            """
            SELECT document_id
            FROM rag.kb_documents WITH (UPDLOCK, HOLDLOCK)
            WHERE document_id = ?
            """,
            document_id,
        )

        if cursor.fetchone() is None:
            raise RuntimeError("Dokumen hilang saat ingestion berjalan.")

        # Hapus hanya di dalam transaction setelah semua embedding siap.
        cursor.execute(
            "DELETE FROM rag.kb_chunks WHERE document_id = ?",
            document_id,
        )

        insert_sql = """
            INSERT INTO rag.kb_chunks (
                document_id,
                chunk_index,
                chunk_text,
                token_count,
                embedding,
                metadata_json,
                is_active,
                created_at
            )
            VALUES (
                ?, ?, ?, ?,
                CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(1536)),
                ?, 1, SYSUTCDATETIME()
            )
        """

        for chunk, embedding in zip(chunks, embeddings, strict=True):
            if len(embedding) != settings.embedding_dim:
                raise RuntimeError(
                    f"Embedding chunk {chunk.chunk_index} tidak berdimensi "
                    f"{settings.embedding_dim}."
                )

            vector_json = json.dumps(embedding, separators=(",", ":"))
            metadata_json = json.dumps(
                {
                    "ingestion_id": ingestion_id,
                    "embedding_model": settings.embedding_model,
                    "embedding_dim": settings.embedding_dim,
                    "normalized_at": _utcnow().isoformat(),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )

            cursor.execute(
                insert_sql,
                document_id,
                chunk.chunk_index,
                chunk.text,
                chunk.token_count,
                vector_json,
                metadata_json,
            )

        cursor.execute(
            """
            UPDATE rag.kb_ingestion_logs
            SET status = 'COMPLETED',
                progress_percent = 100,
                total_chunks = ?,
                processed_chunks = ?,
                error_message = NULL,
                completed_at = SYSUTCDATETIME()
            WHERE ingestion_id = ?
            """,
            len(chunks),
            len(chunks),
            ingestion_id,
        )


def ingest_document(document_id: int, reingest: bool = False) -> dict[str, Any]:
    """
    Ingestion sinkron untuk Fase 4.

    Cocok untuk jumlah dokumen awal atau dokumen pendek/menengah.
    Background worker/queue dapat ditambahkan pada fase berikutnya.
    """
    document = _get_document(document_id)
    ingestion_id = _create_ingestion_log(document_id, reingest=reingest)

    try:
        normalized_text = normalize_text(document["raw_text"])
        chunks = chunk_text(normalized_text)

        _update_ingestion_progress(
            ingestion_id=ingestion_id,
            total_chunks=len(chunks),
            processed_chunks=0,
        )

        embeddings = _embed_chunks(chunks, ingestion_id)

        _save_chunks_transactionally(
            document_id=document_id,
            chunks=chunks,
            embeddings=embeddings,
            ingestion_id=ingestion_id,
        )

        return {
            "message": "Ingestion berhasil diselesaikan.",
            "document_id": document_id,
            "ingestion_id": ingestion_id,
            "status": "COMPLETED",
            "total_chunks": len(chunks),
            "embedding_model": settings.embedding_model,
            "embedding_dimension": settings.embedding_dim,
        }

    except HTTPException:
        raise

    except Exception as exc:
        _mark_ingestion_failed(ingestion_id, str(exc))
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Ingestion gagal.",
                "document_id": document_id,
                "ingestion_id": ingestion_id,
                "error": str(exc),
            },
        ) from exc


def get_latest_ingestion_status(document_id: int) -> dict[str, Any]:
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1
                ingestion_id,
                document_id,
                ingestion_type,
                status,
                progress_percent,
                total_chunks,
                processed_chunks,
                error_message,
                started_at,
                completed_at,
                created_by,
                created_at
            FROM rag.kb_ingestion_logs
            WHERE document_id = ?
            ORDER BY ingestion_id DESC
            """,
            document_id,
        )
        result = _row_to_dict(cursor, cursor.fetchone())

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Belum ada riwayat ingestion untuk dokumen ini.",
        )

    return result
