"""FastAPI application entry point with SPA static serving and CLI runner."""

from __future__ import annotations

import asyncio
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import router as api_router
from backend.api.routes import websocket_game_endpoint
from backend.api.ws import ws_manager
from backend.config import Settings, settings as default_settings
from backend.db.database import init_db


def _safe_resolve_under(base_dir: Path, relative_path: str) -> Path | None:
    """Resolve ``relative_path`` inside ``base_dir`` and block path traversal."""
    resolved_base = base_dir.resolve()
    try:
        candidate = (resolved_base / relative_path).resolve()
    except (OSError, ValueError):
        return None
    if candidate == resolved_base or resolved_base in candidate.parents:
        return candidate
    return None


def create_app(app_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = app_settings or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = cfg
        await init_db(cfg.db_path)
        try:
            yield
        finally:
            await ws_manager.close_all()

    app = FastAPI(title="Diplomacy Web", lifespan=lifespan)
    app.state.settings = cfg
    app.state.game_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = (
        weakref.WeakValueDictionary()
    )

    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Player-Id"],
        )

    @app.middleware("http")
    async def add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; "
            "connect-src 'self' ws: wss:; frame-ancestors 'none'"
        )
        return response

    app.include_router(api_router)

    @app.websocket("/ws/games/{game_id}")
    async def ws_game(websocket: WebSocket, game_id: str) -> None:
        await websocket_game_endpoint(websocket, game_id)

    dist_dir = cfg.frontend_dist_dir.resolve()
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        index_file = dist_dir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path == "api" or full_path.startswith("ws/"):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")

            if full_path:
                candidate = _safe_resolve_under(dist_dir, full_path)
                if candidate is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
                if candidate.is_file():
                    if candidate == index_file:
                        return FileResponse(candidate, headers={"Cache-Control": "no-cache"})
                    return FileResponse(candidate)

            if index_file.is_file():
                return FileResponse(index_file, headers={"Cache-Control": "no-cache"})
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Frontend build missing")

    return app


app = create_app()


def main() -> None:
    uvicorn.run(
        "backend.main:app",
        host=default_settings.host,
        port=default_settings.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
