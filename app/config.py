from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    api_keys: str
    redis_url: str = "redis://localhost:6379/0"
    allowed_client: str | None = None
    cache_ttl_seconds: int = 3600
    allow_external_assets: bool = False
    max_html_bytes: int = 10 * 1024 * 1024
    job_timeout_seconds: int = 120
    result_ttl_seconds: int = 3600

    @property
    def api_key_list(self) -> list[str]:
        return [k.strip() for k in self.api_keys.split(",") if k.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
