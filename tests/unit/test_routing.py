from __future__ import annotations

import pytest

from app.balancer.routing import (
    Backend,
    ModelRouter,
    SmoothWeightedRoundRobin,
    UnknownModelError,
    load_routes_from_dict,
)


@pytest.mark.unit
def test_load_routes_minimal() -> None:
    data = {
        "routes": {
            "m": [{"name": "x", "base_url": "http://h/v1", "weight": 2}],
        }
    }
    r = load_routes_from_dict(data)
    assert "m" in r
    assert r["m"][0] == Backend(name="x", base_url="http://h/v1", weight=2, use_openai_auth=False)


@pytest.mark.unit
def test_unknown_model() -> None:
    router = ModelRouter.from_dict({"routes": {"a": [{"name": "n", "base_url": "http://x/v1", "weight": 1}]}})
    with pytest.raises(UnknownModelError):
        router.select("missing")


@pytest.mark.unit
def test_smooth_wrr_equal_weights_order() -> None:
    backends = [
        Backend(name="a", base_url="http://a/v1", weight=1),
        Backend(name="b", base_url="http://b/v1", weight=1),
    ]
    rr = SmoothWeightedRoundRobin(backends)
    names = [rr.pick().name for _ in range(6)]
    assert names == ["a", "b", "a", "b", "a", "b"]


@pytest.mark.unit
def test_smooth_wrr_weighted_distribution() -> None:
    backends = [
        Backend(name="a", base_url="http://a/v1", weight=3),
        Backend(name="b", base_url="http://b/v1", weight=1),
    ]
    rr = SmoothWeightedRoundRobin(backends)
    counts: dict[str, int] = {}
    n = 12_000
    for _ in range(n):
        name = rr.pick().name
        counts[name] = counts.get(name, 0) + 1
    ratio_a = counts["a"] / n
    assert 0.70 < ratio_a < 0.80, counts


@pytest.mark.unit
def test_router_shared_model_sequence() -> None:
    router = ModelRouter.from_dict(
        {
            "routes": {
                "shared": [
                    {"name": "a", "base_url": "http://a/v1", "weight": 1},
                    {"name": "b", "base_url": "http://b/v1", "weight": 1},
                ],
            }
        }
    )
    seq = [router.select("shared").name for _ in range(4)]
    assert seq == ["a", "b", "a", "b"]


@pytest.mark.unit
def test_no_backends_empty_list_invalid_at_load() -> None:
    with pytest.raises(ValueError):
        load_routes_from_dict({"routes": {"x": []}})