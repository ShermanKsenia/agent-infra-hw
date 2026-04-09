from __future__ import annotations

import asyncio

import httpx
import pytest
import respx

pytestmark = pytest.mark.integration


@respx.mock
async def test_non_streaming_proxy_json(bal_client: httpx.AsyncClient) -> None:
    respx.post("https://upstream.test/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": "m-single",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
            },
            headers={"x-mock-provider": "u1"},
        )
    )
    r = await bal_client.post(
        "/v1/chat/completions",
        json={"model": "m-single", "messages": [{"role": "user", "content": "hi"}], "stream": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["choices"][0]["message"]["content"] == "ok"
    assert r.headers.get("x-mock-provider") == "u1"


@respx.mock
async def test_streaming_proxy_multiple_chunks(bal_client: httpx.AsyncClient) -> None:
    chunks = [b"data: {\"choices\":[{\"delta\":{\"content\":\"a\"}}]}\n\n", b"data: [DONE]\n\n"]

    async def gen():
        for c in chunks:
            yield c
            await asyncio.sleep(0)

    respx.post("https://upstream.test/v1/chat/completions").mock(
        return_value=httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=gen())
    )
    req = {
        "model": "m-single",
        "messages": [{"role": "user", "content": "hi"}],
        "stream": True,
    }
    async with bal_client.stream("POST", "/v1/chat/completions", json=req) as r:
        assert r.status_code == 200
        received: list[bytes] = []
        async for part in r.aiter_raw():
            if part:
                received.append(part)
        joined = b"".join(received)
        assert joined.count(b"data:") >= 2


@respx.mock
async def test_upstream_502_passthrough(bal_client: httpx.AsyncClient) -> None:
    respx.post("https://upstream.test/v1/chat/completions").mock(return_value=httpx.Response(502, text="bad"))
    r = await bal_client.post(
        "/v1/chat/completions",
        json={"model": "m-single", "messages": [{"role": "user", "content": "hi"}], "stream": False},
    )
    assert r.status_code == 502


@respx.mock
async def test_openai_auth_header_forwarded(bal_client: httpx.AsyncClient) -> None:
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "o",
                "object": "chat.completion",
                "created": 1,
                "model": "openai-route",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "x"}, "finish_reason": "stop"}],
            },
        )
    )
    await bal_client.post(
        "/v1/chat/completions",
        json={"model": "openai-route", "messages": [{"role": "user", "content": "hi"}], "stream": False},
    )
    sent = route.calls[0].request
    assert sent.headers.get("authorization") == "Bearer sk-test"


@respx.mock
async def test_client_authorization_forwarded_to_mock_upstream(bal_client: httpx.AsyncClient) -> None:
    route = respx.post("https://upstream.test/v1/chat/completions").mock(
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
    await bal_client.post(
        "/v1/chat/completions",
        json={"model": "m-single", "messages": [{"role": "user", "content": "hi"}], "stream": False},
        headers={"Authorization": "Bearer from-client"},
    )
    sent = route.calls[0].request
    assert sent.headers.get("authorization") == "Bearer from-client"
