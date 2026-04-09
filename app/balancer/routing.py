"""Pure routing and weighted round-robin selection (no I/O)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class UnknownModelError(KeyError):
    """Raised when no route exists for the requested model."""


class NoBackendsError(ValueError):
    """Raised when a model's backend pool is empty."""


@dataclass(frozen=True)
class Backend:
    """Single upstream target for a model."""

    name: str
    base_url: str
    weight: int
    use_openai_auth: bool = False


def load_routes_from_dict(data: dict[str, Any]) -> dict[str, list[Backend]]:
    """Parse routes from a YAML-loaded dict: { model: [ {name, base_url, weight, use_openai_auth?}, ... ] }."""
    raw = data.get("routes") or {}
    if not isinstance(raw, dict):
        raise ValueError("routes must be a mapping")
    out: dict[str, list[Backend]] = {}
    for model, entries in raw.items():
        if not isinstance(model, str) or not model.strip():
            continue
        if not isinstance(entries, list) or not entries:
            raise ValueError(f"model {model!r} must have a non-empty list of backends")
        backends: list[Backend] = []
        for e in entries:
            if not isinstance(e, dict):
                raise ValueError(f"invalid backend entry for {model!r}")
            name = e.get("name")
            base_url = e.get("base_url")
            weight = int(e.get("weight", 1))
            if not name or not base_url:
                raise ValueError(f"backend for {model!r} needs name and base_url")
            if weight < 1:
                raise ValueError(f"weight must be >= 1 for {model!r}/{name}")
            use_auth = bool(e.get("use_openai_auth", False))
            backends.append(
                Backend(
                    name=str(name),
                    base_url=str(base_url).rstrip("/"),
                    weight=weight,
                    use_openai_auth=use_auth,
                )
            )
        out[model.strip()] = backends
    return out


class SmoothWeightedRoundRobin:
    """Smooth weighted round-robin (nginx-style) over a fixed backend list."""

    __slots__ = ("_backends", "_cw")

    def __init__(self, backends: list[Backend]) -> None:
        if not backends:
            raise NoBackendsError("empty backend list")
        self._backends = list(backends)
        self._cw = [0] * len(self._backends)

    def pick(self) -> Backend:
        best = -1
        total = 0
        for i, b in enumerate(self._backends):
            self._cw[i] += b.weight
            total += b.weight
            if best < 0 or self._cw[i] > self._cw[best]:
                best = i
        assert best >= 0
        self._cw[best] -= total
        return self._backends[best]


class ModelRouter:
    """Maps model name -> weighted pick of backend."""

    __slots__ = ("_routes", "_rr")

    def __init__(self, routes: dict[str, list[Backend]]) -> None:
        self._routes = routes
        self._rr: dict[str, SmoothWeightedRoundRobin] = {}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ModelRouter:
        return cls(load_routes_from_dict(data))

    def backends_for(self, model: str) -> list[Backend]:
        if model not in self._routes:
            raise UnknownModelError(model)
        pool = self._routes[model]
        if not pool:
            raise NoBackendsError(model)
        return pool

    def select(self, model: str) -> Backend:
        pool = self.backends_for(model)
        if model not in self._rr:
            self._rr[model] = SmoothWeightedRoundRobin(pool)
        return self._rr[model].pick()
