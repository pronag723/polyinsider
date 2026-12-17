"""Async HTTP client with retry, 429 backoff and a small TTL cache.

The Polymarket Data API rejects requests without a browser-like User-Agent
(returns 403), so we always send one.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (polyinsider/0.1; +https://polymarket.com)",
    "Accept": "application/json",
}


def _make_async_client(timeout: float) -> httpx.AsyncClient:
    """Build an AsyncClient, falling back to no-proxy if the system proxy env is
    unusable (e.g. an unsupported ``socks4://`` scheme in ALL_PROXY)."""
    try:
        return httpx.AsyncClient(headers=_HEADERS, timeout=timeout)
    except (ValueError, ImportError):
        return httpx.AsyncClient(headers=_HEADERS, timeout=timeout, trust_env=False)


class ApiClient:
    """Thin async wrapper around httpx with retry/backoff and GET caching."""

    def __init__(self, *, timeout: float = 30.0, cache_ttl: float = 5.0,
                 max_retries: int = 4) -> None:
        self._client = _make_async_client(timeout)
        self._cache_ttl = cache_ttl
        self._max_retries = max_retries
        self._cache: dict[str, tuple[float, Any]] = {}

    async def __aenter__(self) -> "ApiClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get_json(self, url: str, params: dict | None = None,
                       *, cache: bool = True) -> Any:
        key = httpx.URL(url, params=params or {}).__str__()
        now = time.monotonic()
        if cache and (hit := self._cache.get(key)) and now - hit[0] < self._cache_ttl:
            return hit[1]

        delay = 1.0
        last_exc: Exception | None = None
        for attempt in range(self._max_retries):
            try:
                resp = await self._client.get(url, params=params)
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after", delay))
                    await asyncio.sleep(retry_after)
                    delay = min(delay * 2, 30.0)
                    continue
                resp.raise_for_status()
                data = resp.json()
                if cache:
                    self._cache[key] = (now, data)
                return data
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                # Retry transient errors with exponential backoff.
                status = getattr(getattr(exc, "response", None), "status_code", 0)
                if status and 400 <= status < 500 and status != 429:
                    raise  # client error that won't fix itself
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)
        assert last_exc is not None
        raise last_exc
