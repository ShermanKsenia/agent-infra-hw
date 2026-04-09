from __future__ import annotations

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from app.balancer import main as bal_main
from app.balancer.main import app
from app.balancer.routing import ModelRouter


@pytest.fixture
def test_router() -> ModelRouter:
    data = {
        "routes": {
            "m-single": [
                {"name": "u1", "base_url": "https://upstream.test/v1", "weight": 1},
            ],
            "shared-w": [
                {"name": "a", "base_url": "https://a.test/v1", "weight": 2},
                {"name": "b", "base_url": "https://b.test/v1", "weight": 1},
            ],
            "openai-route": [
                {
                    "name": "openai",
                    "base_url": "https://api.openai.com/v1",
                    "weight": 1,
                    "use_openai_auth": True,
                },
            ],
        }
    }
    return ModelRouter.from_dict(data)


@pytest.fixture
async def bal_client(monkeypatch: pytest.MonkeyPatch, test_router: ModelRouter):
    monkeypatch.setattr(bal_main, "load_router", lambda: test_router)
    s = bal_main.settings.model_copy(update={"telemetry_otlp": False, "openai_api_key": "sk-test"})
    monkeypatch.setattr(bal_main, "settings", s)
    async with LifespanManager(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            yield ac
