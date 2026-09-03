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

    # AI Gateway / Chat Router
    router_base_url: str
    router_api_key: str
    router_model: str = "SmartDev"

    # Embedding Fase 4
    embedding_model: str = "gemini/gemini-embedding-001"
    embedding_dim: int = 1536
    embedding_batch_size: int = 16

    # Chunking Fase 4
    chunk_size_chars: int = 1600
    chunk_overlap_chars: int = 250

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
