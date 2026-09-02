from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_server: str
    db_database: str = "AI_RAG_RSMS"
    db_driver: str = "ODBC Driver 18 for SQL Server"
    db_trusted_connection: str = "yes"
    db_trust_server_certificate: str = "yes"

    admin_username: str
    admin_password: str
    session_secret: str

    upload_dir: str = "storage/uploads"
    max_upload_mb: int = 10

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
