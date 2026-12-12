"""API tests against the real FastAPI app, with fake providers and a temp data folder."""

import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import DEV_USER_ID, AppState
from app.api.schemas import Job
from app.images import ImagePolicy
from app.main import create_app
from app.products.catalog import JsonCatalog
from app.providers.critic.fake import FakeCritic
from app.providers.router import ProviderSlot
from app.providers.tryon.fake import FakeTryOn
from app.settings import BACKEND_ROOT, Settings
from app.storage import LocalStorage
from app.store import InMemoryStore


@pytest.fixture
def state(tmp_path: Path) -> AppState:
    settings = Settings(data_dir=tmp_path)
    return AppState(
        settings=settings,
        store=InMemoryStore(),
        storage=LocalStorage(tmp_path / "files", settings.public_base_url),
        products=JsonCatalog(BACKEND_ROOT / "catalog" / "dev_catalog.json"),
        tryon_slots=[ProviderSlot(FakeTryOn(), 5)],
        critic_slots=[ProviderSlot(FakeCritic(), 5)],
        image_policy=ImagePolicy(),
    )


@pytest.fixture
def client(state: AppState):
    # `with` keeps ONE event loop alive for the whole test, like the real server does.
    # Without it, each request gets its own loop and background jobs are abandoned.
    with TestClient(create_app(state.settings, state)) as client:
        yield client


def png(size=(600, 900)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "gray").save(buf, format="PNG")
    return buf.getvalue()


def wait_for_job(client: TestClient, job_id: str, timeout=5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "working":
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


# --- basics -------------------------------------------------------------------


def test_health_lists_providers(client):
    assert client.get("/health").json() == {"status": "ok", "tryon": ["fake"], "critic": ["fake"]}


def test_me_starts_empty_and_updates_sizes(client):
    me = client.get("/api/me").json()
    assert me["has_photo"] is False and me["photo_url"] is None
    me = client.patch("/api/me", json={"sizes": {"top": "M"}}).json()
    assert me["sizes"] == {"top": "M", "bottom": None, "shoes": None}
    me = client.patch("/api/me", json={"sizes": {"shoes": "US 10"}}).json()
    assert me["sizes"]["top"] == "M", "only sent fields change"


def test_errors_use_the_contract_shape(client):
    r = client.get("/api/jobs/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
    r = client.post("/api/style", json={})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [
        ("http://localhost:5173", True),
        ("http://127.0.0.1:5174", True),  # Vite picked another port: still fine in dev
        ("https://evil.example.com", False),
        ("http://localhost.evil.com:5173", False),  # look-alike host is not local
    ],
)
def test_cors_allows_local_frontends_only(client, origin, allowed):
    r = client.options(
        "/api/me", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
    )
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed


# --- photo --------------------------------------------------------------------


def test_photo_upload_normalizes_stores_and_deletes(client, state):
    r = client.post("/api/photo", files={"photo": ("me.png", png((4000, 6000)), "image/png")})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["has_photo"] is True
    key = state.store.users[me["id"]].photo_key
    stored = Image.open(state.storage.local_path(key))
    assert max(stored.size) == 2048, "normalized at ingest"
    photo_path = me["photo_url"].replace(state.settings.public_base_url, "")
    assert client.get(photo_path).status_code == 200

    assert client.delete("/api/photo").status_code == 204
    assert client.get("/api/me").json()["has_photo"] is False
    assert not state.storage.local_path(key).exists()


@pytest.mark.parametrize(
    ("filename", "content", "mime", "status", "code"),
    [
        ("notes.pdf", b"%PDF-1.4", "application/pdf", 415, "invalid_image"),
        ("broken.png", b"not really a png", "image/png", 415, "invalid_image"),
    ],
)
def test_photo_rejects_bad_files(client, filename, content, mime, status, code):
    r = client.post("/api/photo", files={"photo": (filename, content, mime)})
    assert r.status_code == status
    assert r.json()["error"]["code"] == code


# --- styling pipeline -----------------------------------------------------------


def test_style_job_without_photo_skips_tryon(client):
    r = client.post("/api/style", json={"text": "Christmas party, cozy, under $150"})
    assert r.status_code == 202
    assert "under $150" in r.json()["message"]
    job = wait_for_job(client, r.json()["job_id"])
    assert job["status"] == "done"
    assert 1 <= len(job["looks"]) <= 3
    for look in job["looks"]:
        assert look["total"]["amount_cents"] <= 15000, "never over budget"
        assert look["tryon"]["status"] == "skipped"
        item_sum = sum(i["price"]["amount_cents"] for i in look["items"])
        assert look["total"]["amount_cents"] == item_sum


def test_style_job_with_photo_runs_tryon_and_critic(client, state, tmp_path, monkeypatch):
    # Give every catalog item a garment image so try-on can run (fake provider).
    garment = tmp_path / "garment.png"
    garment.write_bytes(png())
    for p in state.products.products:
        p.tryon_image = str(garment)  # absolute paths are used as-is
    client.post("/api/photo", files={"photo": ("me.png", png(), "image/png")})

    job_id = client.post("/api/style", json={"text": "office day under $200"}).json()["job_id"]
    job = wait_for_job(client, job_id)
    look = job["looks"][0]
    assert look["tryon"]["status"] == "ready"
    assert look["tryon"]["image_url"].startswith("http://localhost:8000/files/tryon/")
    assert look["critic"]["status"] == "ready"
    assert look["critic"]["score"] == 7.7  # FakeCritic's fixed verdict, weighted in code


def test_only_one_job_at_a_time(client, state):
    state.store.add_job(DEV_USER_ID, Job(id="busy", request_text="x", message="x"))
    r = client.post("/api/style", json={"text": "party"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "job_in_progress"


# --- looks and cart -------------------------------------------------------------


def test_save_look_adds_items_to_cart_once(client):
    client.patch("/api/me", json={"sizes": {"top": "M", "bottom": "32x30"}})
    job_id = client.post("/api/style", json={"text": "date night"}).json()["job_id"]
    job = wait_for_job(client, job_id)
    look = job["looks"][0]

    saved = client.post(f"/api/looks/{look['id']}/save").json()
    assert saved["saved"] is True
    client.post(f"/api/looks/{look['id']}/save")  # twice is harmless

    cart = client.get("/api/cart").json()
    items = [i for g in cart["groups"] for i in g["items"]]
    assert len(items) == len(look["items"])
    assert cart["total"]["amount_cents"] == look["total"]["amount_cents"]
    tops = [i for i in items if i["product"]["category"] in ("top", "outerwear")]
    assert all(i["size"] == "M" for i in tops), "uses the user's saved size"
    assert client.get("/api/looks?saved=true").json()["looks"][0]["id"] == look["id"]


def test_cart_add_and_remove(client):
    item = client.post("/api/cart", json={"product_id": "p-oxford-white", "size": "L"}).json()
    assert item["product"]["name"] == "White Oxford Button-Down Shirt"
    assert "tryon_image" not in item["product"], "internal fields never leak"
    assert client.get("/api/cart").json()["total"]["amount_cents"] == 4995
    assert client.delete(f"/api/cart/{item['id']}").status_code == 204
    assert client.delete(f"/api/cart/{item['id']}").status_code == 404
    assert client.post("/api/cart", json={"product_id": "nope"}).status_code == 404


def test_tryon_uses_only_items_with_garment_photos(client, state, tmp_path):
    garment = tmp_path / "shirt.png"
    garment.write_bytes(png())
    for p in state.products.products:
        p.tryon_image = str(garment) if p.id == "p-oxford-white" else None
    client.post("/api/photo", files={"photo": ("me.png", png(), "image/png")})

    job_id = client.post("/api/style", json={"text": "office day"}).json()["job_id"]
    looks = wait_for_job(client, job_id)["looks"]
    by_status = {look["tryon"]["status"] for look in looks}
    with_shirt = [lk for lk in looks if any(i["id"] == "p-oxford-white" for i in lk["items"])]
    assert with_shirt and all(lk["tryon"]["status"] == "ready" for lk in with_shirt)
    without = [lk for lk in looks if lk not in with_shirt]
    assert all(lk["tryon"]["status"] == "failed" for lk in without), by_status
