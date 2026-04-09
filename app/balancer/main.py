"""LLM balancer: routes models to upstream OpenAI-compatible APIs with streaming proxy."""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
import yaml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider

from app.balancer.metrics_extra import init_metrics_instruments, observe_cpu_gauge, record_request
from app.balancer.otel_setup import instrument_fastapi, instrument_httpx_client, setup_telemetry
from app.balancer.routing import ModelRouter, NoBackendsError, UnknownModelError
from app.balancer.settings import BalancerSettings

_logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

settings = BalancerSettings()
router_state: ModelRouter | None = None
_http_client: httpx.AsyncClient | None = None


def load_router() -> ModelRouter:
    path = settings.routes_config_path
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return ModelRouter.from_dict(data or {})


@asynccontextmanager
async def lifespan(app: FastAPI):
    global router_state, _http_client
    # Tests may start/stop ASGI lifespan many times in one process; OTel globals allow only one SDK install.
    if not getattr(app.state, "otel_ready", False):
        if settings.telemetry_otlp:
            setup_telemetry(settings.service_name, settings.otlp_endpoint)
        else:
            trace.set_tracer_provider(TracerProvider())
            reader = InMemoryMetricReader()
            metrics.set_meter_provider(MeterProvider(metric_readers=[reader]))
            app.state.metric_reader = reader
        init_metrics_instruments()
        observe_cpu_gauge()
        app.state.otel_ready = True
    router_state = load_router()
    _http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0),
        follow_redirects=True,
    )
    instrument_httpx_client(_http_client)
    _logger.info("Balancer started, routes from %s", settings.routes_config_path)
    yield
    await _http_client.aclose()
    _http_client = None


app = FastAPI(title="LLM Balancer", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "llm-balancer"}


def _json_error(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"message": message, "type": "invalid_request_error" if status < 500 else "server_error"}},
    )


@app.post("/v1/chat/completions")
async def proxy_chat_completions(request: Request):
    assert router_state is not None and _http_client is not None
    t0 = time.perf_counter()
    body = await request.body()

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        record_request(model="invalid_json", provider="none", status_code=422, duration_s=time.perf_counter() - t0)
        return _json_error(422, "Invalid JSON body")

    if "messages" in data and not isinstance(data.get("messages"), list):
        record_request(model="bad_messages", provider="none", status_code=422, duration_s=time.perf_counter() - t0)
        return _json_error(422, "messages must be a list")

    model_raw = data.get("model")
    if not isinstance(model_raw, str) or not model_raw.strip():
        record_request(model="missing_model", provider="none", status_code=422, duration_s=time.perf_counter() - t0)
        return _json_error(422, "model is required")

    model = model_raw.strip()
    try:
        backend = router_state.select(model)
    except UnknownModelError:
        record_request(model=model, provider="none", status_code=404, duration_s=time.perf_counter() - t0)
        return _json_error(404, f"unknown model route: {model}")
    except NoBackendsError:
        record_request(model=model, provider="none", status_code=503, duration_s=time.perf_counter() - t0)
        return _json_error(503, "no backends configured for model")

    url = f"{backend.base_url}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if backend.use_openai_auth:
        incoming = request.headers.get("authorization")
        if incoming:
            headers["Authorization"] = incoming
        elif settings.openai_api_key:
            headers["Authorization"] = f"Bearer {settings.openai_api_key}"
        else:
            record_request(model=model, provider=backend.name, status_code=500, duration_s=time.perf_counter() - t0)
            return _json_error(500, "OpenAI auth missing: set OPENAI_API_KEY on the balancer or send Authorization: Bearer …")
    else:
        auth = request.headers.get("authorization")
        if auth:
            headers["Authorization"] = auth

    wants_stream = bool(data.get("stream", False))

    if not wants_stream:
        span = tracer.start_span("upstream.chat_completions")
        span.set_attribute("llm.provider", backend.name)
        span.set_attribute("llm.model", model)
        try:
            try:
                r = await _http_client.post(url, content=body, headers=headers)
            except httpx.TimeoutException:
                span.set_attribute("http.status_code", 504)
                record_request(model=model, provider=backend.name, status_code=504, duration_s=time.perf_counter() - t0)
                return _json_error(504, "upstream timeout")
            except httpx.RequestError:
                span.set_attribute("http.status_code", 502)
                record_request(model=model, provider=backend.name, status_code=502, duration_s=time.perf_counter() - t0)
                return _json_error(502, "upstream connection error")
            span.set_attribute("http.status_code", r.status_code)
            record_request(model=model, provider=backend.name, status_code=r.status_code, duration_s=time.perf_counter() - t0)
            ct = r.headers.get("content-type", "application/json")
            extra_headers = {}
            for hk in ("x-mock-provider",):
                if hk in r.headers:
                    extra_headers[hk] = r.headers[hk]
            return Response(
                content=r.content,
                status_code=r.status_code,
                media_type=ct,
                headers=extra_headers,
            )
        finally:
            span.end()

    span = tracer.start_span("upstream.chat_completions_stream")
    span.set_attribute("llm.provider", backend.name)
    span.set_attribute("llm.model", model)
    try:
        cm = _http_client.stream("POST", url, content=body, headers=headers)
        r = await cm.__aenter__()
    except httpx.TimeoutException as e:
        span.set_attribute("http.status_code", 504)
        span.record_exception(e)
        span.end()
        record_request(model=model, provider=backend.name, status_code=504, duration_s=time.perf_counter() - t0)
        return _json_error(504, "upstream timeout")
    except httpx.RequestError as e:
        span.set_attribute("http.status_code", 502)
        span.record_exception(e)
        span.end()
        record_request(model=model, provider=backend.name, status_code=502, duration_s=time.perf_counter() - t0)
        return _json_error(502, "upstream connection error")

    status_code = r.status_code
    span.set_attribute("http.status_code", status_code)
    media_type = r.headers.get("content-type", "text/event-stream")
    stream_headers: dict[str, str] = {}
    if "x-mock-provider" in r.headers:
        stream_headers["x-mock-provider"] = r.headers["x-mock-provider"]

    async def streaming_chunks() -> AsyncIterator[bytes]:
        try:
            async for chunk in r.aiter_bytes():
                yield chunk
        except httpx.TimeoutException as e:
            span.record_exception(e)
            raise
        except httpx.RequestError as e:
            span.record_exception(e)
            raise
        finally:
            await cm.__aexit__(None, None, None)
            span.end()
            record_request(model=model, provider=backend.name, status_code=status_code, duration_s=time.perf_counter() - t0)

    return StreamingResponse(
        streaming_chunks(),
        status_code=status_code,
        media_type=media_type,
        headers=stream_headers,
    )


instrument_fastapi(app)
