"""Roast My Closet over HTTP: closet pieces, mix & match, roasts, and per-user isolation."""

import io
import time

from PIL import Image

from app.providers.closet.base import ItemTags
from app.providers.errors import ProviderError


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(buf, format="PNG")
    return buf.getvalue()


def upload(client, headers=None):
    return client.post(
        "/api/closet", files={"photo": ("piece.png", png(), "image/png")}, headers=headers or {}
    )


def poll(client, path, done=("done", "failed"), field="status", headers=None, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(path, headers=headers or {}).json()
        if body[field] in done:
            return body
        time.sleep(0.02)
    raise AssertionError(f"{path} never reached {done}")


def wait_ready(client, item_id, headers=None):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        items = client.get("/api/closet", headers=headers or {}).json()["items"]
        item = next(i for i in items if i["id"] == item_id)
        if item["status"] != "tagging":
            return item
        time.sleep(0.02)
    raise AssertionError("piece never recognized")


def test_add_recognize_fix_and_delete(linq_client, closet_provider):
    closet_provider.queue = [
        ItemTags(name="Black slim jeans", category="bottom", colors=["black"], formality="casual")
    ]
    r = upload(linq_client)
    assert r.status_code == 201 and r.json()["status"] == "tagging"
    assert r.json()["image_url"].startswith("http://localhost:8000/files/closet/")
    item = wait_ready(linq_client, r.json()["id"])
    assert (item["name"], item["category"], item["status"]) == (
        "Black slim jeans",
        "bottom",
        "ready",
    )

    fixed = linq_client.patch(
        f"/api/closet/{item['id']}", json={"name": "Black skinny jeans", "colors": ["black"]}
    ).json()
    assert fixed["name"] == "Black skinny jeans" and fixed["category"] == "bottom"

    assert linq_client.delete(f"/api/closet/{item['id']}").status_code == 204
    assert linq_client.get("/api/closet").json()["items"] == []
    assert linq_client.delete(f"/api/closet/{item['id']}").status_code == 404


def test_naming_a_piece_that_was_not_recognized(linq_client, closet_provider):
    closet_provider.queue = [ProviderError("fake", "vision down"), ProviderError("fake", "down")]
    first = wait_ready(linq_client, upload(linq_client).json()["id"])
    assert first["status"] == "failed" and first["name"] is None
    r = linq_client.patch(f"/api/closet/{first['id']}", json={"name": "red floral dress"})
    assert (r.json()["category"], r.json()["status"]) == ("dress", "ready")

    second = wait_ready(linq_client, upload(linq_client).json()["id"])
    r = linq_client.patch(f"/api/closet/{second['id']}", json={"name": "my lucky charm"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"


def test_mix_and_match(linq_client, closet_provider):
    r = linq_client.post("/api/closet/mix", json={"occasion": "dinner date"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "closet_incomplete"

    closet_provider.queue = [
        ItemTags(name="White shirt", category="top", colors=["white"], formality="smart casual"),
        ItemTags(name="Black jeans", category="bottom", colors=["black"], formality="casual"),
    ]
    for _ in range(2):
        wait_ready(linq_client, upload(linq_client).json()["id"])
    r = linq_client.post("/api/closet/mix", json={"occasion": "dinner date"})
    assert r.status_code == 202
    mix = poll(linq_client, f"/api/closet/mix/{r.json()['mix_id']}")
    assert mix["status"] == "done"
    combo = mix["combos"][0]
    assert [i["name"] for i in combo["items"]] == ["White shirt", "Black jeans"]
    assert combo["score"] == 7.9  # weighted in code from the fake's sub-scores


def test_roast(linq_client, linq_state):
    r = linq_client.post(
        "/api/roast",
        files={"photo": ("fit.png", png(), "image/png")},
        data={"occasion": "office party"},
    )
    assert r.status_code == 202
    roast = poll(linq_client, f"/api/roast/{r.json()['roast_id']}")
    assert roast["status"] == "done" and roast["score"] == 7.7
    assert roast["reason"] and roast["one_fix"] and roast["occasion"] == "office party"
    roasts = linq_state.storage.root / "roasts"
    assert not [f for f in roasts.rglob("*") if f.is_file()], "outfit photo deleted after"


def test_each_user_only_sees_their_own_closet(linq_client, linq_state):
    mine = upload(linq_client).json()["id"]  # the local dev user
    other = linq_state.store.user_by_phone("+15550001111").user.id
    session = linq_state.store.claim_link(linq_state.store.create_link_token(other))
    theirs = {"Authorization": f"Bearer {session}"}

    assert linq_client.get("/api/closet", headers=theirs).json()["items"] == []
    assert linq_client.delete(f"/api/closet/{mine}", headers=theirs).status_code == 404
    r = linq_client.post("/api/roast", files={"photo": ("f.png", png(), "image/png")})
    assert linq_client.get(f"/api/roast/{r.json()['roast_id']}", headers=theirs).status_code == 404
