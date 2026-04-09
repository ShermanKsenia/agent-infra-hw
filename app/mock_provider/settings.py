from pydantic_settings import BaseSettings, SettingsConfigDict


class MockProviderSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supported_models: str = "mock-alpha,shared-demo"
    provider_label: str = "mock"
    artificial_latency_ms: int = 0

    def model_ids(self) -> list[str]:
        return [m.strip() for m in self.supported_models.split(",") if m.strip()]
