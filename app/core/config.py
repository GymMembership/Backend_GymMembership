from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str
    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False
    frontend_origins: str = "http://localhost:8080"
    webhook_secret: str = Field(min_length=16)
    enable_mock_payments: bool = False
    currency: str = "USD"
    gym_timezone: str = "UTC"

    @model_validator(mode="after")
    def safe_for_production(self):
        if self.environment == "production":
            if self.enable_mock_payments:
                raise ValueError("ENABLE_MOCK_PAYMENTS must be false in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        return self

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.frontend_origins.split(",") if o.strip()]

    def today(self) -> date:
        return datetime.now(ZoneInfo(self.gym_timezone)).date()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
