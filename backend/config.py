from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "kharcha-api"
    app_version: str = "1.0.0"
    api_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./kharcha.db"
    database_path: str = ""
    sarvam_api_key: str = ""
    sarvam_voice_agents_api_key: str = ""
    cowork_api_key: str = ""
    jwt_secret_key: str = "kharcha-dev-jwt-secret-change-in-production-32bytes"
    voice_agent_tools_key: str = ""
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:4173,http://127.0.0.1:4173"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def resolved_database_url(self) -> str:
        raw_path = (self.database_path or "").strip()
        if raw_path:
            if raw_path.startswith("sqlite:"):
                return raw_path
            # Absolute paths like /data/kharcha.db become sqlite:////data/kharcha.db
            return f"sqlite:///{raw_path}"
        return self.database_url

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def sarvam_configured(self) -> bool:
        return bool(self.sarvam_api_key and self.sarvam_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
