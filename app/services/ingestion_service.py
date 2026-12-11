import json
import logging
from typing import Any, Dict

from app.core.config import settings
from app.repositories.database import db_connection
from app.services.chunking_service import chunk_text
from app.services.embedding_service import embedding_service
from app.services.text_normalizer import normalize_text

logger = logging.getLogger(__name__)


class IngestionService:
    def _get_document(self, document_id: int) -> Dict[str, Any] | None:
        with db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT d.document_id, d.title, d.raw_text, d.category_id, d.source_id,
                       d.document_status, d.is_active
                FROM rag.kb_documents d
                WHERE d.document_id = ?
                """,
                (document_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cols = [c[0] for c in cur.description]
            return dict(zip(cols, row))

    def _delete_old_chunks(self, conn, document_id: int) -> int:
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM rag.kb_chunks WHERE document_id = ?",
            (document_id,),
        )
        old_count = cur.fetchone()[0]
        cur.execute(
            "DELETE FROM rag.kb_chunks WHERE document_id = ?",
            (document_id,),
        )
        return old_count

    def _save_chunks(self, conn, document_id: int, chunks: list, embeddings: list) -> int:
        cur = conn.cursor()
        saved = 0
        metadata_template = {
            "embedding_model": settings.embedding_model,
            "embedding_dim": settings.embedding_dim,
        }
        for chunk, embedding in zip(chunks, embeddings):
            meta = dict(metadata_template)
            meta["chunk_token_count"] = chunk.token_count
            meta_json = json.dumps(meta, separators=(",", ":"))
            embedding_json = json.dumps(embedding, separators=(",", ":"))
            cur.execute(
                """
                INSERT INTO rag.kb_chunks
                    (document_id, chunk_index, chunk_text, token_count,
                     embedding, metadata_json, is_active, created_at)
                VALUES (?, ?, ?, ?, CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(%d)), ?, 1, SYSUTCDATETIME())
                """ % settings.embedding_dim,
                (
                    document_id,
                    chunk.chunk_index,
                    chunk.text,
                    chunk.token_count,
                    embedding_json,
                    meta_json,
                ),
            )
            saved += 1
        return saved

    def _log_ingestion(self, conn, document_id: int, ingestion_type: str,
                       status: str, progress: int, total_chunks: int | None = None,
                       error_message: str | None = None) -> int:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO rag.kb_ingestion_logs
                (document_id, ingestion_type, status, progress_percent,
                 total_chunks, processed_chunks, error_message,
                 started_at, completed_at, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, SYSUTCDATETIME(),
                    CASE WHEN ? IN ('COMPLETED','FAILED') THEN SYSUTCDATETIME() ELSE NULL END,
                    'ADMIN_PORTAL', SYSUTCDATETIME())
            """,
            (
                document_id,
                ingestion_type,
                status,
                progress,
                total_chunks,
                total_chunks if total_chunks else 0,
                error_message,
                status,
            ),
        )
        cur.execute("SELECT @@IDENTITY AS new_id")
        row = cur.fetchone()
        return int(row[0]) if row and row[0] else 0

    def ingest_document(self, document_id: int, reingest: bool = False) -> Dict[str, Any]:
        doc = self._get_document(document_id)
        if not doc:
            raise RuntimeError(f"Dokumen dengan id={document_id} tidak ditemukan.")

        raw_text = doc.get("raw_text") or ""
        try:
            normalized = normalize_text(raw_text)
        except ValueError as exc:
            # Teks terlalu pendek / kosong -> gagal ingest, log FAILED
            with db_connection() as conn:
                self._log_ingestion(
                    conn, document_id,
                    "REINGEST" if reingest else "MANUAL",
                    "FAILED", 0, error_message=str(exc),
                )
            raise RuntimeError(f"Dokumen tidak dapat diproses: {exc}")

        try:
            chunks = chunk_text(normalized)
        except ValueError as exc:
            with db_connection() as conn:
                self._log_ingestion(
                    conn, document_id,
                    "REINGEST" if reingest else "MANUAL",
                    "FAILED", 0, error_message=str(exc),
                )
            raise RuntimeError(f"Chunking gagal: {exc}")

        ingestion_type = "REINGEST" if reingest else "MANUAL"

        with db_connection() as conn:
            # Hapus chunk lama bila reingest
            if reingest:
                self._delete_old_chunks(conn, document_id)

            # Log awal (PROCESSING)
            self._log_ingestion(
                conn, document_id, ingestion_type, "PROCESSING", 10,
                total_chunks=len(chunks),
            )

        # Embedding (sync panggilan ke gateway; batas waktu di embedding_service)
        try:
            embeddings = embedding_service._create_sync([c.text for c in chunks], max_sleep_s=28.0)
        except Exception as exc:
            logger.error(f"EMBEDDING ERROR doc {document_id}: {exc}", exc_info=True)
            with db_connection() as conn:
                self._log_ingestion(
                    conn, document_id, ingestion_type, "FAILED", 0,
                    total_chunks=len(chunks), error_message=f"Embedding: {exc}",
                )
            raise RuntimeError(f"Embedding gagal: {exc}")

        if len(embeddings) != len(chunks):
            raise RuntimeError(
                f"Jumlah embedding ({len(embeddings)}) tidak sama dengan chunk ({len(chunks)})."
            )

        with db_connection() as conn:
            saved = self._save_chunks(conn, document_id, chunks, embeddings)
            # Tandai dokumen sudah di-ingest
            conn.cursor().execute(
                """
                UPDATE rag.kb_documents
                SET document_status = 'ACTIVE', is_active = 1
                WHERE document_id = ?
                """,
                (document_id,),
            )
            self._log_ingestion(
                conn, document_id, ingestion_type, "COMPLETED", 100,
                total_chunks=len(chunks),
            )

        return {
            "message": f"Dokumen '{doc.get('title')}' berhasil di-ingest.",
            "status": "COMPLETED",
            "document_id": document_id,
            "total_chunks": saved,
            "embedding_model": settings.embedding_model,
        }

    def get_latest_ingestion_status(self, document_id: int) -> Dict[str, Any]:
        with db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT TOP 1 status, progress_percent, total_chunks, error_message
                FROM rag.kb_ingestion_logs
                WHERE document_id = ?
                ORDER BY created_at DESC, ingestion_id DESC
                """,
                (document_id,),
            )
            row = cur.fetchone()
            if not row:
                return {"status": "NOT_INGESTED", "progress_percent": 0}
            cols = [c[0] for c in cur.description]
            return dict(zip(cols, row))


ingestion_service = IngestionService()
