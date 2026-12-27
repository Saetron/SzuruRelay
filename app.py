import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from config import config
from routes.admin import admin_router
from routes.favorites import favorites_router
from routes.posts import posts_router
from routes.proxy import proxy_router
from routes.tags import tags_router
from routes.users import users_router
from services.http_client import close_http_client, get_http_client
from services.json_utils import FastJSONResponse

VERSION_FILE = Path(__file__).parent / "VERSION"
__version__ = VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else "2.1.2"

_MEDIA_PREFIXES = ("/data/", "/thumbnails/", "/avatars/")


class SelectiveGZipMiddleware:
    """Apply GZip compression to API responses while bypassing binary media streams."""

    def __init__(self, app: ASGIApp, minimum_size: int = 1024):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path", "").startswith(_MEDIA_PREFIXES):
            await self.app(scope, receive, send)
            return
        await self.gzip(scope, receive, send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup tasks
    yield
    # Shutdown tasks
    await close_http_client()


def create_app() -> FastAPI:
    app = FastAPI(
        title="SzuruRelay",
        description="Danbooru to Szurubooru API Translation Proxy",
        version=__version__,
        default_response_class=FastJSONResponse,
        lifespan=lifespan,
    )

    app.add_middleware(SelectiveGZipMiddleware, minimum_size=1024)

    # Health check endpoint
    @app.get("/health")
    async def health_check(request: Request):
        payload = {
            "status": "healthy",
            "version": __version__,
            "backend_url": config.SZURUBOORU_URL,
            "reverse_proxy_mode": config.REVERSE_PROXY_MODE,
        }
        status_code = 200

        check_backend = request.query_params.get("check_backend", "").strip().lower()
        if check_backend in ("true", "1", "yes"):
            client = get_http_client()
            try:
                resp = await client.get(
                    f"{config.SZURUBOORU_API_URL}/info",
                    timeout=3.0,
                )
                reachable = resp.status_code < 500
            except httpx.RequestError:
                reachable = False

            payload["backend_reachable"] = reachable
            if not reachable:
                payload["status"] = "degraded"
                status_code = 503

        return FastJSONResponse(payload, status_code=status_code)

    # Register API routers
    app.include_router(posts_router)
    app.include_router(tags_router)
    app.include_router(favorites_router)
    app.include_router(users_router)
    app.include_router(proxy_router)
    app.include_router(admin_router)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", config.SERVICE_PORT))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=config.DEBUG)
