from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import dispose_engine
from app.errors import register_error_handlers
from app.routers import health, objects, spaces


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Objects in Meta Quest API",
        version="0.1.0",
        description="Objetos virtuales anclados con Spatial Anchors de Meta. "
        "Contrato de referencia: docs/api/openapi.yaml.",
        lifespan=lifespan,
    )
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(spaces.router)
    app.include_router(objects.router)
    return app


app = create_app()
