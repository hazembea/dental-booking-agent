"""Application configuration — validated at startup, no secrets in code."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_env: str = "development"
    app_name: str = "dental-booking-agent"
    log_level: str = "INFO"
    secret_key: str = Field(default="dev-only-insecure-key-change-me-32chars")

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/clinic.db"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # LLM
    llm_provider: str = "nvidia"
    llm_base_url: str = "https://integrate.api.nvidia.com/v1"
    llm_model: str = "nvidia/llama-3.3-nemotron-super-49b-v1"
    llm_api_key: str = "changeme"
    llm_timeout_s: int = 60
    llm_max_retries: int = 3
    llm_fallback_model: str = "meta/llama-3.1-8b-instruct"

    # Budgets
    max_steps_per_turn: int = 10
    max_tokens_per_turn: int = 8000
    max_cost_usd_per_session: float = 0.50
    max_cost_usd_per_day: float = 50.00

    # Telegram
    client_bot_token: str = "changeme"
    secretary_bot_token: str = "changeme"
    secretary_chat_ids: str = ""  # comma-separated
    manager_chat_ids: str = ""  # comma-separated

    # Google Calendar
    google_service_account_file: str = "./secrets/google-sa.json"
    google_calendar_id_clinic: str = ""
    google_calendar_id_manager: str = ""
    calendar_timeout_s: int = 15
    timezone: str = "Africa/Cairo"

    # SendGrid
    sendgrid_api_key: str = "changeme"
    sendgrid_from_email: str = "bookings@clinic.example"
    sendgrid_from_name: str = "Dental Clinic"

    # Admin
    admin_base_url: str = "http://localhost:8000"
    admin_magic_link_ttl_min: int = 30
    admin_allowed_emails: str = ""

    # Booking policy
    booking_slot_minutes: int = 30
    booking_work_start: str = "09:00"
    booking_work_end: str = "21:00"
    booking_min_lead_hours: int = 2

    @field_validator("secret_key")
    @classmethod
    def check_secret(cls, v: str) -> str:
        if v == "dev-only-insecure-key-change-me-32chars":
            return v
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 chars")
        return v

    @property
    def secretary_ids(self) -> list[int]:
        return [int(x) for x in self.secretary_chat_ids.split(",") if x.strip().isdigit()]

    @property
    def manager_ids(self) -> list[int]:
        return [int(x) for x in self.manager_chat_ids.split(",") if x.strip().isdigit()]

    @property
    def allowed_admin_emails(self) -> list[str]:
        return [x.strip().lower() for x in self.admin_allowed_emails.split(",") if x.strip()]

    def ensure_dirs(self) -> None:
        Path("./data").mkdir(exist_ok=True)
        Path("./secrets").mkdir(exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
