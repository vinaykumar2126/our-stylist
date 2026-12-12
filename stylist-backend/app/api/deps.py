"""Shared app state and request dependencies (auth)."""

import asyncio
from dataclasses import dataclass, field

from fastapi import Request

from app.api.errors import ApiError
from app.images import ImagePolicy
from app.products.base import ProductSource
from app.providers.closet.base import ClosetProvider
from app.providers.critic.base import CriticProvider
from app.providers.messaging.base import MessagingChannel
from app.providers.router import ProviderSlot
from app.providers.tryon.base import TryOnProvider
from app.settings import Settings
from app.storage import Storage
from app.store import InMemoryStore, UserRecord

# The single local user while AUTH_MODE=dev (no login yet).
DEV_USER_ID = "00000000-0000-4000-8000-000000000001"


@dataclass
class AppState:
    settings: Settings
    store: InMemoryStore
    storage: Storage
    products: ProductSource
    tryon_slots: list[ProviderSlot[TryOnProvider]]
    critic_slots: list[ProviderSlot[CriticProvider]]
    image_policy: ImagePolicy = field(default_factory=ImagePolicy)
    closet_slots: list[ProviderSlot[ClosetProvider]] = field(default_factory=list)
    messaging: MessagingChannel | None = None  # Linq; None when LINQ_API_KEY isn't set
    # Keep references to background jobs so they aren't garbage-collected mid-run.
    tasks: set[asyncio.Task] = field(default_factory=set)

    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task


def get_state(request: Request) -> AppState:
    return request.app.state.stylist


def current_user(request: Request) -> UserRecord:
    """Who is calling.

    `Authorization: Bearer <session token>` (from an iMessage link, POST /api/session) -> that
    user, so the website shows the same photo, looks and cart as their iMessage chat.
    No token (dev mode) -> the local dev user. Unknown/expired token -> 401.

    TODO(auth): also accept Supabase access tokens here; nothing else in the API changes.
    """
    state = get_state(request)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        record = state.store.user_for_session(auth[7:].strip())
        if record is None:
            raise ApiError(401, "unauthorized", "Your session has expired. Open your latest link.")
        return record
    return state.store.get_or_create_user(DEV_USER_ID)
