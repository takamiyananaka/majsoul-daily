"""Configuration models for Majsoul daily automation."""

from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _validate_hhmm(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Time must be in HH:MM format, got: {value!r}")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Time out of range in HH:MM format: {value!r}")
    return f"{hour:02d}:{minute:02d}"


class AppConfig(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="MAJSOUL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    server_url: str = Field(
        default="https://game.maj-soul.com/1/",
        description="Mahjong Soul web client URL.",
    )
    headless: bool = Field(
        default=False,
        description="Run Chromium in headless mode.",
    )
    viewport_width: int = Field(default=1280, ge=800)
    viewport_height: int = Field(default=720, ge=600)

    user_data_dir: Path = Field(default=Path("browser_profile"))
    templates_dir: Path = Field(default=Path("templates"))
    logs_dir: Path = Field(default=Path("logs"))

    match_threshold: float = Field(default=0.82, ge=0.5, le=0.99)
    action_delay_sec: float = Field(default=1.2, ge=0.2, le=10.0)
    page_load_timeout_ms: int = Field(default=60_000, ge=10_000)
    game_ready_timeout_sec: float = Field(default=180.0, ge=15.0, le=300.0)
    max_popup_closes: int = Field(default=12, ge=1, le=50)
    max_buy_attempts: int = Field(default=30, ge=1, le=100)

    # Optional game credentials (prefer persistent browser_profile over storing credentials).
    email: str | None = Field(default=None)
    password: SecretStr | None = Field(default=None)

    # Scheduling configuration: fixed time overrides random window when set.
    fixed_run_time: str | None = Field(
        default=None,
        description="Optional fixed daily run time in HH:MM (24h). Overrides random window.",
    )
    random_window_start: str = Field(
        default="11:00",
        description="Start of daily random run window in HH:MM (24h).",
    )
    random_window_end: str = Field(
        default="13:00",
        description="End of daily random run window in HH:MM (24h).",
    )
    transient_retry_interval_minutes: int = Field(
        default=30,
        ge=1,
        le=240,
        description="Minutes to wait before retrying after maintenance/network errors.",
    )
    transient_max_retries: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Max retry attempts for transient maintenance/network failures.",
    )

    # Email notification settings (loaded exclusively from .env / environment).
    smtp_enabled: bool = Field(default=False)
    smtp_host: str = Field(default="smtp.qq.com")
    smtp_port: int = Field(default=465, ge=1, le=65535)
    smtp_user: str | None = Field(default=None)
    smtp_password: SecretStr | None = Field(default=None)
    notify_to: str | None = Field(default=None)

    @field_validator("fixed_run_time", mode="before")
    @classmethod
    def _check_fixed_time(cls, value: str | None) -> str | None:
        return _validate_hhmm(value)

    @field_validator("random_window_start", "random_window_end", mode="before")
    @classmethod
    def _check_window_time(cls, value: str) -> str:
        validated = _validate_hhmm(value)
        if validated is None:
            raise ValueError("Random window boundary cannot be empty")
        return validated

    def ensure_directories(self) -> None:
        """Create required runtime directories if they do not exist."""
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        self.templates_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
