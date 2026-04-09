from __future__ import annotations

import httpx
import pytest
import respx
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from app.balancer.main import app as balancer_app
from app.mock_provider.main import app as mock_app

pytestmark = pytest.mark.observability


async def test_mock_provider_health() -> None:
    async with LifespanManager(mock_app):
        async with AsyncClient(transport=ASGITransport(app=mock_app), base_url="http://mock") as ac:
            r = await ac.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body.get("status") == "ok"
    assert "service" in body


@respx.mock
async def test_balancer_health(bal_client: httpx.AsyncClient) -> None:
    r = await bal_client.get("/health")
    assert r.status_code == 200
    assert r.json().get("status") == "ok"


@respx.mock
async def test_metrics_recorded_after_request(bal_client: httpx.AsyncClient) -> None:
    respx.post("https://upstream.test/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": "m-single",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "z"}, "finish_reason": "stop"}],
            },
        )
    )
    reader = balancer_app.state.metric_reader
    _ = reader.get_metrics_data()
    await bal_client.post(
        "/v1/chat/completions",
        json={"model": "m-single", "messages": [{"role": "user", "content": "h"}], "stream": False},
    )
    data = reader.get_metrics_data()
    assert data is not None
    names: set[str] = set()
    for rm in data.resource_metrics:
        for sm in rm.scope_metrics:
            for m in sm.metrics:
                names.add(m.name)
    assert "llm_balancer_http_server_requests_total" in names
