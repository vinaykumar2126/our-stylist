"""Helpers for tests that drive the real webhook with signed Linq events and a FakeChannel.

Requests are signed independently here with the Standard Webhooks scheme Linq documents, so a
mistake in app/webhooks.py can't hide behind a shared helper.
"""

import base64
import hashlib
import hmac
import io
import json
import re
import time
import uuid

from fastapi.testclient import TestClient
from PIL import Image

from app.providers.messaging.fake import FakeChannel

SECRET = "whsec_" + base64.b64encode(b"super-secret-signing-key-123456").decode()
PHONE, CHAT, GROUP = "+14155550100", "chat-abc", "group-xyz"
PHOTO_URL = "https://cdn.linqapp.com/me.png"


def sign(body: bytes, secret: str = SECRET, msg_id="msg_1", ts: int | None = None) -> dict:
    ts = ts if ts is not None else int(time.time())
    key = base64.b64decode(secret.removeprefix("whsec_"))
    digest = hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    return {
        "webhook-id": msg_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
    }


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (600, 900), "gray").save(buf, format="PNG")
    return buf.getvalue()


def message_event(
    text=None, image_url=None, *, is_me=False, group=False, event_id=None, phone=PHONE
) -> dict:
    parts = []
    if image_url:
        parts.append({"type": "media", "url": image_url, "mime_type": "image/png"})
    if text:
        parts.append({"type": "text", "value": text})
    return {
        "api_version": "v3",
        "webhook_version": "2026-02-03",
        "event_type": "message.received",
        "event_id": event_id or str(uuid.uuid4()),
        "data": {
            "id": str(uuid.uuid4()),
            "direction": "inbound",
            "chat": {"id": GROUP if group else CHAT, "is_group": group},
            "sender_handle": {"handle": phone, "is_me": is_me},
            "parts": parts,
        },
    }


def group_event(text: str | None, phone: str = PHONE, photo: bool = False) -> dict:
    return message_event(text, PHOTO_URL if photo else None, group=True, phone=phone)


def heart(message_id: str, voter: str, chat_id: str = GROUP) -> dict:
    return {
        "event_type": "reaction.added",
        "event_id": str(uuid.uuid4()),
        "data": {
            "chat_id": chat_id,
            "message_id": message_id,
            "reaction_type": "love",
            "is_from_me": False,
            "from": voter,
        },
    }


def post(client: TestClient, event: dict, secret: str = SECRET):
    body = json.dumps(event).encode()
    return client.post("/webhooks/linq", content=body, headers=sign(body, secret))


def wait_until(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("condition not met in time")


def texts(channel: FakeChannel, chat_id: str | None = None) -> list[str]:
    return [m.get("text") or "" for m in channel.sent if chat_id in (None, m["chat_id"])]


def photos_by_look(channel: FakeChannel, chat_id: str) -> dict[int, str]:
    """Look number -> message id of its try-on. They finish in any order: match the label."""
    found = {}
    for m in channel.sent:
        label = re.match(r"Look (\d+):", m.get("text") or "")
        if m["chat_id"] == chat_id and m.get("image") and label:
            found[int(label.group(1))] = m["message_id"]
    return found
