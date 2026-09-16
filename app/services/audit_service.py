import hashlib
from typing import Any

from app.core.config import settings
from app.repositories.database import db_connection


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def write_chat_audit(
    *,
    client_ip: str,
    message: str,
    message_preview: str,
    intent: str | None,
    retrieval_status: str | None,
    source_count: int,
    is_sensitive_input: bool,
    response_status: str,
    error_code: str | None = None,
) -> None:
    """
    Audit tidak boleh membuat endpoint chat gagal bila pencatatan bermasalah.
    Tidak menyimpan IP mentah dan tidak menyimpan teks mentah sensitif.
    """
    if not settings.chat_audit_enabled:
        return

    try:
        ip_hash = _sha256(f"{settings.chat_ip_hash_salt}:{client_ip}")
        message_hash = _sha256(message)

        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO rag.chat_audit_logs (
                    client_ip_hash,
                    message_hash,
                    message_preview,
                    intent,
                    retrieval_status,
                    source_count,
                    is_sensitive_input,
                    response_status,
                    error_code
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ip_hash,
                message_hash,
                message_preview,
                intent,
                retrieval_status,
                source_count,
                int(is_sensitive_input),
                response_status,
                error_code,
            )
    except Exception:
        # Audit failure tidak boleh menghentikan layanan chatbot.
        pass
