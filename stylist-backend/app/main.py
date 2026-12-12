"""FastAPI app: the backend for every channel (website now, iMessage via Linq).

Run locally:  make api   (http://localhost:8000, interactive docs at /docs)
"""

import logging

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.closet_routes import router as closet_router
from app.api.deps import AppState
from app.api.errors import install_error_handlers
from app.api.routes import router
from app.config import closet_slots, critic_slots, load_config, tryon_slots
from app.products.catalog import JsonCatalog
from app.providers.messaging.linq import LinqChannel
from app.settings import BACKEND_ROOT, Settings, get_settings
from app.storage import LocalStorage
from app.store import InMemoryStore
from app.webhooks import router as webhooks_router

# Browser origins on this machine, any port (dev only). Anchored by Starlette (full match).
LOCAL_ORIGIN = r"http://(localhost|127\.0\.0\.1)(:\d+)?"


def create_app(settings: Settings | None = None, state: AppState | None = None) -> FastAPI:
    settings = settings or get_settings()
    files_dir = settings.data_dir / "files"
    state = state or AppState(
        settings=settings,
        store=InMemoryStore(),
        storage=LocalStorage(files_dir, settings.public_base_url),
        products=JsonCatalog(settings.catalog_path),
        tryon_slots=tryon_slots(),
        critic_slots=critic_slots(),
        image_policy=load_config().images,
        closet_slots=closet_slots(),
        messaging=(
            LinqChannel(settings.linq_api_key, settings.linq_base_url)
            if settings.linq_api_key
            else None
        ),
    )

    app = FastAPI(title="Stylist API", version="1.0", description="Contract: docs/API.md")
    app.state.stylist = state
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # Dev only: a frontend on any local port (Vite moves to 5174+ when 5173 is busy).
        allow_origin_regex=LOCAL_ORIGIN if settings.auth_mode == "dev" else None,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Cache-Control"],
    )
    install_error_handlers(app)
    app.include_router(router)
    app.include_router(closet_router)
    app.include_router(webhooks_router)
    if isinstance(state.storage, LocalStorage):
        # DEV ONLY: serves stored photos/try-ons at /files/<key> (see app/storage.py).
        app.mount("/files", StaticFiles(directory=state.storage.root), name="files")
    return app


def build() -> FastAPI:
    """Entry point for uvicorn (loads .env first)."""
    load_dotenv(BACKEND_ROOT / ".env")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    return create_app()
