from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    cors_origins: str = "http://localhost:3000"

    scrape_cron_hour: str = "*/1"
    scrape_cron_minute: str = "0"

    smtp_email: str = ""
    smtp_password: str = ""
    smtp_to: str = ""

    discord_webhook_url: str = ""

    entity_min_articles: int = 2

    admin_api_key: str = ""
    admin_password: str = ""

    import_storage_dir: str = "/var/lib/coonet/imports"
    import_max_rows: int = 200_000

    @field_validator("secret_key")
    @classmethod
    def _reject_placeholder_secret(cls, v: str) -> str:
        if v in ("change-me", "change-me-in-production", ""):
            raise ValueError(
                "SECRET_KEY must be set to a secure random value — "
                "do not use the placeholder from .env.example"
            )
        return v

    class Config:
        env_file = ".env"


settings = Settings()
