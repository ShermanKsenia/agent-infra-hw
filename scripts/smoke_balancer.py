#!/usr/bin/env python3
"""Send sample chat requests to the running balancer (after `docker compose up`)."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None  # type: ignore[misc, assignment]


def _load_dotenv_files() -> None:
    """Populate os.environ from `.env` (repo root, then cwd). Shell exports still win if override=False."""
    if load_dotenv is None:
        return
    repo_root = Path(__file__).resolve().parent.parent
    load_dotenv(repo_root / ".env", override=False)
    load_dotenv(Path.cwd() / ".env", override=False)


_load_dotenv_files()

BASE = os.environ.get("BALANCER_BASE_URL", "http://localhost:8080").rstrip("/")


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE, timeout=120.0) as client:
        r = await client.get("/health")
        print("health:", r.status_code, r.json())

        payload = {
            "model": "mock-a-alpha",
            "messages": [{"role": "user", "content": "hi"}],
            "stream": False,
        }
        r = await client.post("/v1/chat/completions", json=payload)
        print("non-stream mock-a-alpha:", r.status_code, r.text[:500])

        payload["model"] = "shared-demo"
        payload["stream"] = True
        async with client.stream("POST", "/v1/chat/completions", json=payload) as r:
            print("stream shared-demo status:", r.status_code, "ct:", r.headers.get("content-type"))
            n = 0
            async for line in r.aiter_lines():
                if line.startswith("data:"):
                    n += 1
                    print(" ", line[:120])
                if n >= 4:
                    break

        print("--- weighted distribution probe (shared-demo) ---")
        counts: dict[str, int] = {}
        for i in range(12):
            payload = {"model": "shared-demo", "messages": [{"role": "user", "content": str(i)}], "stream": False}
            r = await client.post("/v1/chat/completions", json=payload)
            if r.status_code != 200:
                print("error", r.status_code, r.text)
                continue
            body = r.json()
            text = body["choices"][0]["message"]["content"]
            label = r.headers.get("x-mock-provider", "?")
            counts[label] = counts.get(label, 0) + 1
            print(i, label, text[:60])
        print("counts:", counts)
        
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if api_key:
            r = await client.post(
                "/v1/chat/completions",
                json={"model": "openai/gpt-4o-mini", "messages": [{"role": "user", "content": "Say hi in one word."}], "stream": False},
                headers={"Authorization": f"Bearer {api_key}"},
            )
            print("openai/gpt-4o-mini:", r.status_code)
            try:
                print(json.dumps(r.json(), indent=2)[:800])
            except json.JSONDecodeError:
                print(r.text[:800])
        else:
            print(
                "skip gpt-4o-mini (set OPENAI_API_KEY in the environment or in a `.env` file "
                "at the repo root; run `pip install -e .` so this script can load it)"
            )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.ConnectError as e:
        print("Cannot connect to", BASE, "- start the stack:", e, file=sys.stderr)
        sys.exit(1)
