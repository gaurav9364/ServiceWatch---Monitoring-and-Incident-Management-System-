from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://servicewatch:servicewatch_dev@localhost:5432/servicewatch"
    redis_url: str = "redis://localhost:6379/0"
    monitor_allowed_origins: str = "http://demo:8083"
    demo_origin: str = "http://demo:8083"
    cache_ttl_seconds: int = Field(10, ge=1, le=120)
    poll_seconds: int = Field(2, ge=1, le=30)

@lru_cache
def settings():
    return Settings()
