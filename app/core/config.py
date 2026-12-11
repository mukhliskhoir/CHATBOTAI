from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # SQL Server
    db_server: str
    db_database: str = "AI_RAG_RSMS"
    db_driver: str = "ODBC Driver 18 for SQL Server"
    db_trusted_connection: str = "yes"
    db_trust_server_certificate: str = "yes"
    db_user: str = ""
    db_password: str = ""

    # Portal Admin
    admin_username: str
    admin_password: str
    session_secret: str

    # Upload
    upload_dir: str = "storage/uploads"
    max_upload_mb: int = 10

    # AI Gateway / Router / Chat
    router_base_url: str
    router_api_key: str
    router_model: str = "COMBOCODE"
    router_fallback_model: str = ""
    # Jalur rewrite query pakai combo cepat sendiri; kosong = ikut router_model.
    rewrite_model: str = ""
    # "minimal" menonaktifkan reasoning panjang pada model hybrid (COMBO-REWRITE)
    # agar max_tokens habis untuk konten, bukan thinking (audit 30 Sep/7 Okt).
    rewrite_reasoning_effort: str = ""

    # Embedding
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536
    embedding_batch_size: int = 16
    embedding_base_url: str = ""
    embedding_api_key: str = ""

    # Chunking
    chunk_size_chars: int = 1600
    chunk_overlap_chars: int = 250

    # RAG Retrieval
    rag_top_k: int = 3
    rag_max_cosine_distance: float = 0.30

    # OmniRoute Chat
    chat_temperature: float = 0.2
    chat_max_tokens: int = 200

    # Timeout bertingkat (detik). Total = deadline keras endpoint.
    timeout_intent_s: float = 2.0
    timeout_embedding_s: float = 3.0
    timeout_retrieval_s: float = 1.0
    timeout_llm_s: float = 7.0
    timeout_deterministic_llm_s: float = 2.5
    timeout_total_s: float = 10.0
    # Rewrite query LLM (Layer 2.5): timeout keras + token kecil agar output
    # singkat dan tidak menggerogoti deadline total.
    timeout_rewrite_s: float = 4.0
    rewrite_max_tokens: int = 128

    # Guardrail, Rate Limit, dan Audit
    chat_rate_limit_requests: int = 20
    chat_rate_limit_window_seconds: int = 60
    chat_max_message_length: int = 2000
    chat_audit_enabled: bool = True
    chat_ip_hash_salt: str

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)

        if not path.is_absolute():
            # relatif terhadap ROOT proyek (bukan package app/) agar file fisik
            # cocok dengan kolom source_reference di DB (konsistensi re-ingest).
            project_root = Path(__file__).resolve().parents[2]
            path = project_root / path

        path.mkdir(parents=True, exist_ok=True)
        return path


settings = Settings()