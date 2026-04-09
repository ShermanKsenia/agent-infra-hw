"""ASGI app: minimal OpenAI-compatible chat completions + health."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.mock_provider.settings import MockProviderSettings

_settings = MockProviderSettings()
app = FastAPI(title="Mock LLM Provider", version="0.1.0")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "mock_provider", "provider": _settings.provider_label}


def _ensure_model_allowed(model: str | None) -> str:
    if not model or not str(model).strip():
        raise HTTPException(status_code=400, detail={"error": {"message": "model is required", "type": "invalid_request_error"}})
    m = str(model).strip()
    allowed = set(_settings.model_ids())
    if m not in allowed:
        raise HTTPException(
            status_code=404,
            detail={"error": {"message": f"unknown model: {m}", "type": "invalid_request_error"}},
        )
    return m


@app.post("/v1/chat/completions")
async def chat_completions(request: Request) -> Any:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse(
            status_code=400,
            content={"error": {"message": "Invalid JSON body", "type": "invalid_request_error"}},
        )
    messages = body.get("messages")
    if not isinstance(messages, list):
        return JSONResponse(
            status_code=422,
            content={"error": {"message": "messages must be a list", "type": "invalid_request_error"}},
        )
    model = _ensure_model_allowed(body.get("model"))
    stream = bool(body.get("stream", False))

    if _settings.artificial_latency_ms > 0:
        await asyncio.sleep(_settings.artificial_latency_ms / 1000.0)

    if stream:

        async def sse() -> Any:
            cid = f"chatcmpl-{uuid.uuid4().hex[:12]}"
            created = int(time.time())
            chunks = [
                {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]},
                {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {"content": f"[{_settings.provider_label}] "}, "finish_reason": None}]},
                {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {"content": "hello"}, "finish_reason": None}]},
                {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            ]
            for c in chunks:
                line = "data: " + json.dumps(c) + "\n\n"
                yield line.encode("utf-8")
                await asyncio.sleep(0.02)
            yield b"data: [DONE]\n\n"

        return StreamingResponse(
            sse(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Mock-Provider": _settings.provider_label,
            },
        )

    cid = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
    payload = {
        "id": cid,
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": f"[{_settings.provider_label}] mock reply for {model}",
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
    }
    return JSONResponse(content=payload, headers={"X-Mock-Provider": _settings.provider_label})
