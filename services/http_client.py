import importlib.util
from typing import Optional

import httpx

_HTTP2_AVAILABLE = importlib.util.find_spec("h2") is not None

# Reusable HTTP client instance
_client: Optional[httpx.AsyncClient] = None


def get_http_client() -> httpx.AsyncClient:
    """Get or create the global AsyncClient for upstream requests"""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            http2=_HTTP2_AVAILABLE,
            timeout=httpx.Timeout(30.0, connect=10.0),
            limits=httpx.Limits(
                max_keepalive_connections=30,
                max_connections=100,
                keepalive_expiry=30.0,
            ),
            follow_redirects=True,
        )
    return _client


async def close_http_client():
    """Close the global AsyncClient on application shutdown"""
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
        _client = None
