from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "phone-support-agent"
    api_prefix: str = "/api"

    dashscope_api_key: str | None = Field(
        default=None,
        validation_alias="DASHSCOPE_API_KEY",
    )
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_model: str = "text-embedding-v4"
    embedding_dimensions: int = 1024
    llm_model: str = "qwen-plus"
    llm_temperature: float = 0.7
    enable_remote_rerank: bool = False
    amap_web_service_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "AMAP_WEB_SERVICE_KEY",
            "AMAP_API_KEY",
            "AMAP_KEY",
            "GAODE_WEB_SERVICE_KEY",
            "GAODE_MAP_KEY",
            "GAODE_KEY",
        ),
    )
    amap_base_url: str = "https://restapi.amap.com"
    mcp_mode: str = "embedded"
    mcp_sse_url: str = "http://localhost:8001/sse"
    model_routing_enabled: bool = True

    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "phone_support_chunks"

    redis_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/phone_support"

    chunk_size: int = 512
    chunk_overlap: int = 50
    retrieval_top_k: int = 20
    query_cache_ttl_seconds: int = 3600
    embedding_cache_ttl_seconds: int = 86400
    rate_limit_ip_per_minute: int = 10
    rate_limit_user_per_minute: int = 30
    rate_limit_global_per_minute: int = 100
    circuit_failure_rate_threshold: float = 0.5
    circuit_window_seconds: int = 10
    circuit_open_seconds: int = 30
    min_relevance_score: float = 0.3
    low_relevance_behavior: str = "ask_followup"
    first_packet_buffer_size: int = 50

    @field_validator("dashscope_api_key", "amap_web_service_key", mode="before")
    @classmethod
    def normalize_blank_api_keys(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = str(value).strip()
        return value or None

    model_config = SettingsConfigDict(
        env_file=(".env.example", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
