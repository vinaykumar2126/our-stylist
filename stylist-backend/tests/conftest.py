"""Shared fixtures: the real FastAPI app with fake providers and a fake Linq channel."""

import pytest
from fastapi.testclient import TestClient

from app.api.deps import AppState
from app.images import ImagePolicy
from app.main import create_app
from app.products.catalog import JsonCatalog
from app.providers.closet.fake import FakeCloset
from app.providers.critic.fake import FakeCritic
from app.providers.messaging.fake import FakeChannel
from app.providers.router import ProviderSlot
from app.providers.tryon.fake import FakeTryOn
from app.settings import BACKEND_ROOT, Settings
from app.storage import LocalStorage
from app.store import InMemoryStore
from tests.linq_helpers import PHOTO_URL, SECRET, png


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel(attachments={PHOTO_URL: png()})


@pytest.fixture
def closet_provider() -> FakeCloset:
    """Fake recognizer/stylist; tests queue the next recognition results on `.queue`."""
    return FakeCloset()


@pytest.fixture
def linq_state(tmp_path, channel, closet_provider) -> AppState:
    """App state with Linq enabled and a garment photo for every catalog item."""
    settings = Settings(data_dir=tmp_path, linq_webhook_secret=SECRET)
    garment = tmp_path / "garment.png"
    garment.write_bytes(png())
    catalog = JsonCatalog(BACKEND_ROOT / "catalog" / "dev_catalog.json")
    for p in catalog.products:
        p.tryon_image = str(garment)
    return AppState(
        settings=settings,
        store=InMemoryStore(),
        storage=LocalStorage(tmp_path / "files", settings.public_base_url),
        products=catalog,
        tryon_slots=[ProviderSlot(FakeTryOn(), 5)],
        critic_slots=[ProviderSlot(FakeCritic(), 5)],
        image_policy=ImagePolicy(),
        messaging=channel,
        closet_slots=[ProviderSlot(closet_provider, 5)],
    )


@pytest.fixture
def linq_client(linq_state):
    # `with` keeps one event loop alive, so background webhook handling runs like in production.
    with TestClient(create_app(linq_state.settings, linq_state)) as client:
        yield client
