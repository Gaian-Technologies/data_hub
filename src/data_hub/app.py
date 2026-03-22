from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api import build_router
from .config import Settings
from .runtime import HubRuntime


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    runtime = HubRuntime(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await runtime.start()
        app.state.runtime = runtime
        yield
        await runtime.stop()

    app = FastAPI(
        title="data_hub",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(build_router())
    return app
