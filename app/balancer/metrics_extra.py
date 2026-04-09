"""Application-level counters/histograms and CPU observable gauge (lazy init after MeterProvider)."""

from __future__ import annotations

import psutil
from opentelemetry import metrics
from opentelemetry.metrics import Observation

_meter: metrics.Meter | None = None
_request_counter = None
_request_duration = None
_process = psutil.Process()
_cpu_gauge_registered = False


def init_metrics_instruments() -> None:
    """Call after `metrics.set_meter_provider(...)` so instruments are not no-op."""
    global _meter, _request_counter, _request_duration
    if _request_counter is not None:
        return
    _meter = metrics.get_meter("llm.balancer", "0.1.0")
    _request_counter = _meter.create_counter(
        "llm_balancer_http_server_requests_total",
        description="Total HTTP requests handled by the balancer",
    )
    _request_duration = _meter.create_histogram(
        "llm_balancer_http_server_request_duration_seconds",
        description="Wall time to complete balancer response (including streaming body)",
        unit="s",
    )


def _cpu_callback(options: object):
    yield Observation(_process.cpu_percent(interval=0.05) / 100.0)


def observe_cpu_gauge() -> None:
    """Register CPU utilization observable gauge once per process."""
    global _cpu_gauge_registered
    if _cpu_gauge_registered:
        return
    assert _meter is not None
    _meter.create_observable_gauge(
        "llm_balancer_process_cpu_utilization_ratio",
        callbacks=[_cpu_callback],
        description="Process CPU utilization ratio (0-1), sampled via psutil",
    )
    _cpu_gauge_registered = True


def record_request(*, model: str, provider: str, status_code: int, duration_s: float) -> None:
    if _request_counter is None or _request_duration is None:
        return
    attrs = {
        "http.status_code": status_code,
        "llm.model": model,
        "llm.provider": provider,
    }
    _request_counter.add(1, attrs)
    _request_duration.record(duration_s, attrs)
