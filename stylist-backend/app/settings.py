"""App settings from environment variables (see .env.example). Secrets never live here."""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseModel):
    # "dev": every request is the same local dev user (no login). Supabase auth comes later.
    auth_mode: str = "dev"
    # Browser origins allowed to call the API (the frontend's dev and preview servers).
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    # Public URL of this backend, used to build image URLs the frontend and Linq can load.
    public_base_url: str = "http://localhost:8000"
    # Public URL of the website, used in texted "see your cart" links.
    public_web_url: str = "http://127.0.0.1:5173"
    data_dir: Path = BACKEND_ROOT / "data"
    catalog_path: Path = BACKEND_ROOT / "catalog" / "dev_catalog.json"

    # Linq (iMessage). Empty = Linq disabled; the webhook rejects all requests.
    linq_api_key: str = ""
    linq_webhook_secret: str = ""
    linq_base_url: str = "https://api.linqapp.com/api/partner/v3"


@lru_cache
def get_settings() -> Settings:
    env = os.environ
    s = Settings(
        auth_mode=env.get("AUTH_MODE", "dev"),
        public_base_url=env.get("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"),
        public_web_url=env.get("PUBLIC_WEB_URL", "http://127.0.0.1:5173").rstrip("/"),
        linq_api_key=env.get("LINQ_API_KEY", ""),
        linq_webhook_secret=env.get("LINQ_WEBHOOK_SECRET", ""),
    )
    if extra := env.get("CORS_ORIGINS"):
        s.cors_origins += [o.strip() for o in extra.split(",") if o.strip()]
    if data_dir := env.get("DATA_DIR"):
        s.data_dir = Path(data_dir)
    if s.auth_mode != "dev":
        raise RuntimeError(f"AUTH_MODE={s.auth_mode!r} isn't supported yet (only 'dev')")
    return s
