from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or defaults."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "development"
    storage_backend: str = "sqlite"
    gcp_project_id: str | None = None
    static_dir: str | None = None

    database_url: str = "sqlite:///./natal_missionario.db"
    secret_key: str = "dev-secret-change-in-production-natal-missionario-2026"
    data_encryption_key: str | None = None
    google_api_key: str | None = None
    access_token_expire_minutes: int = 240
    cookie_name: str = "nm_session"
    cookie_secure: bool = False

    admin_name: str = "Coordenação Natal Missionário"
    admin_email: str = "admin@natalmissionario.org"
    admin_password: str = "dev-local-only"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


settings = Settings()
