"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from atrium import __version__
from atrium.api.routes import chat, knowledge, reports, status
from atrium.config import Settings, get_settings
from atrium.container import Container


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = container or Container.build(settings)
        app.state.container = services
        await services.start()
        logging.getLogger("atrium").info(
            "Atrium %s ready on %s:%s", __version__, settings.host, settings.port
        )
        try:
            yield
        finally:
            await services.stop()

    app = FastAPI(title="Atrium", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for router in (status.router, chat.router, reports.router, knowledge.router):
        app.include_router(router, prefix="/api")
    return app
