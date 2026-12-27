"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.chat import router as chat_router
from app.api.eval import router as eval_router
from app.api.health import router as health_router
from app.api.ops import router as ops_router
from app.api.voice import router as voice_router
from app.api.webhooks import router as webhooks_router
from app.core.brands import load_all_brand_configs


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate brand configurations at startup (§14)."""
    load_all_brand_configs()
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="Dellivery NDR Rescue",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.include_router(health_router)
    application.include_router(webhooks_router)
    application.include_router(eval_router)
    application.include_router(chat_router)
    application.include_router(ops_router)
    application.include_router(voice_router)

    dist_dir = Path("web/dist")
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @application.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            target = dist_dir / full_path
            if full_path and target.exists() and target.is_file():
                return FileResponse(target)
            return FileResponse(dist_dir / "index.html")

    return application


app = create_app()
