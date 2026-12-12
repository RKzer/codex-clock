"""FastAPI application factory and PWA hosting."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from . import api
from .config import REPO_ROOT, Settings, load_settings
from .deepseek import DeepSeekBalanceClient
from .storage import Database

logger = logging.getLogger("codex_clock")


def create_app(
    settings: Settings | None = None,
    *,
    start_background_workers: bool = True,
    deepseek_transport=None,
) -> FastAPI:
    resolved = settings or load_settings()
    db = Database(resolved.db_path)
    deepseek = DeepSeekBalanceClient(db, resolved, transport=deepseek_transport)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.initialize()
        if not resolved.pwa_dir.is_dir():
            logger.warning("PWA directory not found: %s", resolved.pwa_dir)
        ds_task = None
        if start_background_workers and deepseek.configured:
            ds_task = asyncio.create_task(deepseek.run_forever(), name="deepseek-refresh")
        try:
            yield
        finally:
            deepseek.stop()
            if ds_task is not None:
                ds_task.cancel()
                try:
                    await ds_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

    app = FastAPI(title="Codex Clock", version=api.VERSION, lifespan=lifespan)
    app.state.settings = resolved
    app.state.db = db
    app.state.deepseek = deepseek

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path in ("/", "/index.html", "/app.js", "/i18n.js", "/styles.css", "/sw.js"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.include_router(api.router, prefix="/api/v1")

    @app.get("/ca.crt")
    async def download_public_ca() -> Response:
        ca_path = REPO_ROOT / "certs" / "CodexClock-LAN-RootCA.crt"
        if not ca_path.is_file():
            raise HTTPException(status_code=404, detail="public CA certificate not exported yet")
        data = ca_path.read_bytes()
        if b"-----BEGIN CERTIFICATE-----" not in data or b"PRIVATE KEY" in data:
            raise HTTPException(status_code=500, detail="invalid public certificate file")
        return Response(
            content=data,
            media_type="application/x-x509-ca-cert",
            headers={
                "Content-Disposition": 'attachment; filename="CodexClock-LAN-RootCA.crt"',
                "Cache-Control": "no-store",
            },
        )

    if resolved.pwa_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(resolved.pwa_dir), html=True), name="pwa")

    return app


def create_default_app() -> FastAPI:
    return create_app()
