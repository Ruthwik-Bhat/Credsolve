"""Application configuration."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Runtime settings with sensible defaults for the prototype."""

    database_url: str = "sqlite:///./smart_dialer.db"
    reservation_ttl_seconds: int = 120
    recovery_interval_seconds: int = 30
    minimum_safe_answer_rate: float = 0.10
    max_predictive_overdial_ratio: float = 3.0
    provider_health_threshold: float = 0.5
    answer_rate_degradation_threshold: float = 0.30
    default_answer_rate: float = 0.30
    default_avg_talk_time_seconds: float = 120.0
    default_avg_setup_time_seconds: float = 8.0

    class Config:
        env_prefix = "SMART_DIALER_"


settings = Settings()
