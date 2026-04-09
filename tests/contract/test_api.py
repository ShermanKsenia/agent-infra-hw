from __future__ import annotations

import httpx
import pytest
import respx

pytestmark = pytest.mark.contract


async def test_requires_messages_list(bal_client: httpx.AsyncClient) -> None:
    r = await bal_client.post("/v1/chat/completions", json={"model": "m-single", "messages": "nope", "stream": False})
    assert r.status_code == 422
    body = r.json()
    assert "error" in body


@respx.mock
async def test_invalid_json_body(bal_client: httpx.AsyncClient) -> None:
    r = await bal_client.post(
        "/v1/chat/completions",
        content=b"not-json",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 422


@respx.mock
async def test_missing_model(bal_client: httpx.AsyncClient) -> None:
    r = await bal_client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "x"}], "stream": False},
    )
    assert r.status_code == 422


@respx.mock
async def test_unknown_model_route(bal_client: httpx.AsyncClient) -> None:
    r = await bal_client.post(
        "/v1/chat/completions",
        json={"model": "not-in-config", "messages": [{"role": "user", "content": "x"}], "stream": False},
    )
    assert r.status_code == 404
    assert "error" in r.json()


@respx.mock
async def test_non_stream_success_shape(bal_client: httpx.AsyncClient) -> None:
    respx.post("https://upstream.test/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "id1",
                "object": "chat.completion",
                "created": 1,
                "model": "m-single",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "c"}, "finish_reason": "stop"},
                ],
            },
        )
    )
    r = await bal_client.post(
        "/v1/chat/completions",
        json={"model": "m-single", "messages": [{"role": "user", "content": "x"}], "stream": False},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["object"] == "chat.completion"
    assert data["choices"][0]["message"]["role"] == "assistant"
    assert "content" in data["choices"][0]["message"]
