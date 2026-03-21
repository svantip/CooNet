from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://newscraper:newscraper_dev@db:5432/newscraper"
    secret_key: str = "change-me"
    cors_origins: str = "http://localhost:3000"

    scrape_cron_hour: str = "*/1"
    scrape_cron_minute: str = "0"

    smtp_email: str = ""
    smtp_password: str = ""
    smtp_to: str = ""

    discord_webhook_url: str = ""

    class Config:
        env_file = ".env"


settings = Settings()
