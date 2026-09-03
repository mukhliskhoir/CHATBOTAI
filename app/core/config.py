from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # SQL Server
    db_server: str
    db_database: str = "AI_RAG_RSMS"
    db_driver: str = "ODBC Driver 18 for SQL Server"
    db_trusted_connection: str = "yes"
    db_trust_server_certificate: str = "yes"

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
    router_model: str = "SmartDev"

    # Embedding
    embedding_model: str = "gemini/gemini-embedding-001"
    embedding_dim: int = 1536
    embedding_batch_size: int = 16

    # Chunking
    chunk_size_chars: int = 1600
    chunk_overlap_chars: int = 250

    # RAG Retrieval
    rag_top_k: int = 5
    rag_max_cosine_distance: float = 0.35

    # SmartDev Chat
    chat_temperature: float = 0.2
    chat_max_tokens: int = 500

    # Fase 9 — Guardrail, rate limit, dan audit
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
            project_root = Path(__file__).resolve().parents[2]
            path = project_root / path

        path.mkdir(parents=True, exist_ok=True)
        return path


settings = Settings()
