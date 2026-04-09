from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BalancerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    routes_config_path: Path = Path("/app/config/routes.yaml")
    openai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("OPENAI_API_KEY", "BALANCER_OPENAI_API_KEY"),
    )
    otlp_endpoint: str = "otel-collector:4317"
    service_name: str = "llm-balancer"
    # When false, use in-process metrics (InMemoryMetricReader) and a minimal tracer — for tests without collector.
    # Env: TELEMETRY_OTLP (pydantic-settings) or override on the instance in tests.
    telemetry_otlp: bool = True
