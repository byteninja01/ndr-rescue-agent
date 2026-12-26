"""FastAPI application entrypoint."""

from fastapi import FastAPI

from app.api.eval import router as eval_router
from app.api.health import router as health_router
from app.api.webhooks import router as webhooks_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="Dellivery NDR Rescue",
        version="0.1.0",
    )
    application.include_router(health_router)
    application.include_router(webhooks_router)
    application.include_router(eval_router)
    return application


app = create_app()
