from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    port: int = 3000
    log_level: Literal["debug", "info", "warning", "error", "critical"] = "info"

    database_url: str
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    llm_timeout_seconds: float = 30.0

    # Pool sized against the pgvector/pgvector:pg16 default of max_connections=100
    # (see docker-compose.yml). max=10 leaves ample headroom for psql, migrations,
    # and additional app instances; min=2 keeps a couple of connections warm.
    db_pool_min_size: int = 2
    db_pool_max_size: int = 10

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


settings = Settings()# type: ignore[call-arg]  # raises at import if DATABASE_URL is unset
    

