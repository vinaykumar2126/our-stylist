"""Linq (iMessage) tests: signatures, the webhook endpoint, conversations, and the HTTP client.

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

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import AppState
from app.images import ImagePolicy
from app.main import create_app
from app.products.catalog import JsonCatalog
from app.providers.critic.fake import FakeCritic
from app.providers.messaging.fake import FakeChannel
from app.providers.messaging.linq import LinqChannel
from app.providers.router import ProviderSlot
from app.providers.tryon.fake import FakeTryOn
from app.settings import BACKEND_ROOT, Settings
from app.storage import LocalStorage
from app.store import InMemoryStore
from app.webhooks import InvalidSignature, verify_signature

SECRET = "whsec_" + base64.b64encode(b"super-secret-signing-key-123456").decode()
PHONE, CHAT = "+14155550100", "chat-abc"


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


# --- signature verification -----------------------------------------------------------


def test_valid_signature_passes():
    body = b'{"event_type":"message.received"}'
    verify_signature(SECRET, sign(body), body)


@pytest.mark.parametrize(
    "tamper",
    [
        lambda h, b: (h, b + b" "),  # body changed after signing
        lambda h, b: ({**h, "webhook-id": "other"}, b),  # id changed
        lambda h, b: ({**h, "webhook-signature": "v1,AAAA"}, b),  # wrong signature
        lambda h, b: ({k: v for k, v in h.items() if k != "webhook-signature"}, b),  # missing
    ],
)
def test_tampered_requests_are_rejected(tamper):
    body = b'{"event_type":"message.received"}'
    headers, body2 = tamper(sign(body), body)
    with pytest.raises(InvalidSignature):
        verify_signature(SECRET, headers, body2)


def test_wrong_secret_and_replays_are_rejected():
    body = b"{}"
    other = "whsec_" + base64.b64encode(b"a-different-secret").decode()
    with pytest.raises(InvalidSignature):
        verify_signature(other, sign(body), body)
    with pytest.raises(InvalidSignature, match="tolerance"):
        verify_signature(SECRET, sign(body, ts=int(time.time()) - 600), body)  # 10 min old


def test_one_valid_signature_among_several_passes():
    body = b"{}"
    headers = sign(body)
    headers["webhook-signature"] = "v1,bm90LXZhbGlk " + headers["webhook-signature"]
    verify_signature(SECRET, headers, body)


# --- webhook endpoint + conversations ---------------------------------------------------


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel(attachments={"https://cdn.linqapp.com/me.png": png()})


@pytest.fixture
def state(tmp_path, channel) -> AppState:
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
    )


@pytest.fixture
def client(state):
    with TestClient(create_app(state.settings, state)) as client:
        yield client


def message_event(text=None, image_url=None, *, is_me=False, group=False, event_id=None) -> dict:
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
            "chat": {"id": CHAT, "is_group": group},
            "sender_handle": {"handle": PHONE, "is_me": is_me},
            "parts": parts,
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


def texts(channel: FakeChannel) -> list[str]:
    return [m.get("text") or "" for m in channel.sent]


def test_webhook_is_disabled_without_a_secret(client, state):
    state.settings.linq_webhook_secret = ""
    assert post(client, message_event("hi")).status_code == 503


def test_forged_webhook_is_rejected(client, channel):
    forged = "whsec_" + base64.b64encode(b"attacker-guess").decode()
    assert post(client, message_event("hi"), secret=forged).status_code == 401
    time.sleep(0.1)
    assert channel.sent == []


def test_retries_are_handled_once(client, channel):
    event = message_event("hi", event_id="evt-1")
    assert post(client, event).status_code == 200
    assert post(client, event).status_code == 200  # Linq retry: same event_id
    wait_until(lambda: len(channel.sent) >= 1)
    time.sleep(0.1)
    assert len(channel.sent) == 1


def test_greeting_gets_onboarding(client, channel):
    post(client, message_event("hi"))
    wait_until(lambda: channel.sent)
    assert "full-body photo" in channel.sent[0]["text"]


def test_own_and_group_messages_are_ignored(client, channel):
    post(client, message_event("hi", is_me=True))
    post(client, message_event("hi", group=True))
    time.sleep(0.2)
    assert channel.sent == []


def test_photo_is_saved_from_imessage(client, channel, state):
    post(client, message_event(image_url="https://cdn.linqapp.com/me.png"))
    wait_until(lambda: channel.sent)
    assert "Got your photo" in channel.sent[0]["text"]
    record = state.store.user_by_phone(PHONE)
    assert record.photo_key and state.storage.local_path(record.photo_key).exists()

    post(client, message_event("delete my photo"))
    wait_until(lambda: len(channel.sent) == 2)
    assert "deleted" in channel.sent[1]["text"]
    assert record.photo_key is None


def test_full_styling_conversation_and_heart_saves(client, channel, state):
    post(client, message_event(image_url="https://cdn.linqapp.com/me.png"))
    wait_until(lambda: channel.sent)
    post(client, message_event("Christmas party, cozy, under $150"))
    wait_until(lambda: any(t.startswith("That's all") for t in texts(channel)))

    sent = texts(channel)
    assert sent[1].startswith("On it!") and "under $150" in sent[1]  # quick acknowledgement
    assert sent[2].startswith("Here are")  # outfits with prices and links
    assert "$" in sent[2] and "http" in sent[2]
    images = [m for m in channel.sent if m.get("image")]
    assert images, "try-on photos are sent"
    assert "⭐ 7.7/10" in images[0]["text"]  # Critic verdict in the caption
    assert channel.typing == [CHAT]

    # ❤️ on the first try-on photo saves that look and fills the cart.
    reaction = {
        "event_type": "reaction.added",
        "event_id": str(uuid.uuid4()),
        "data": {
            "chat_id": CHAT,
            "message_id": images[0]["message_id"],
            "reaction_type": "love",
            "is_from_me": False,
        },
    }
    before = len(channel.sent)
    post(client, reaction)
    wait_until(lambda: len(channel.sent) > before)
    assert channel.sent[-1]["text"].startswith("Saved ❤️")
    user_id = state.store.user_by_phone(PHONE).user.id
    assert state.store.cart_items(user_id)
    assert any(look.saved for look in state.store.looks(user_id))


def test_save_by_number_and_busy_guard(client, channel, state):
    post(client, message_event("office day under $200"))
    wait_until(lambda: any(t.startswith("That's all") for t in texts(channel)))
    post(client, message_event("save 2"))
    wait_until(lambda: texts(channel)[-1].startswith("Saved"))
    user_id = state.store.user_by_phone(PHONE).user.id
    assert state.store.latest_job(user_id).looks[1].saved

    post(client, message_event("save 9"))
    wait_until(lambda: "only sent" in texts(channel)[-1])


# --- the real Linq HTTP client, against a mock transport ------------------------------


async def test_linq_channel_sends_the_documented_request_shape():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"message": {"id": "msg-123"}})

    linq = LinqChannel(
        "tok", "https://api.linqapp.com/api/partner/v3", transport=httpx.MockTransport(handler)
    )
    out = await linq.send_image(CHAT, "https://example.com/look.png", "Look 1")

    request = seen[0]
    assert request.url.path == f"/api/partner/v3/chats/{CHAT}/messages"
    assert request.headers["authorization"] == "Bearer tok"
    parts = json.loads(request.content)["message"]["parts"]
    assert parts == [
        {"type": "media", "url": "https://example.com/look.png"},
        {"type": "text", "value": "Look 1"},
    ]
    assert out.message_id == "msg-123"


async def test_linq_errors_become_provider_errors():
    from app.providers.errors import ProviderError, ProviderRejected

    def handler(status):
        return httpx.MockTransport(lambda r: httpx.Response(status, json={"error": "x"}))

    with pytest.raises(ProviderRejected):
        await LinqChannel("t", "https://x", transport=handler(400)).send_text(CHAT, "hi")
    with pytest.raises(ProviderError):
        await LinqChannel("t", "https://x", transport=handler(500)).send_text(CHAT, "hi")


# --- group chats: styling on request + ❤️ voting --------------------------------------

GROUP = "group-xyz"


def group_event(text: str, phone: str = PHONE) -> dict:
    event = message_event(text, group=True)
    event["data"]["chat"]["id"] = GROUP
    event["data"]["sender_handle"]["handle"] = phone
    return event


def heart(message_id: str, voter: str) -> dict:
    return {
        "event_type": "reaction.added",
        "event_id": str(uuid.uuid4()),
        "data": {
            "chat_id": GROUP,
            "message_id": message_id,
            "reaction_type": "love",
            "is_from_me": False,
            "from": voter,
        },
    }


def ballots_by_look(channel: FakeChannel) -> dict[int, str]:
    """Look number -> message id. Try-ons finish in any order, so match by the "Look N" label."""
    ballots = {}
    for m in channel.sent:
        if m["chat_id"] == GROUP and (match := re.match(r"Look (\d+):", m.get("text") or "")):
            ballots[int(match.group(1))] = m["message_id"]
    return ballots


def group_texts(channel: FakeChannel) -> list[str]:
    return [m.get("text") or "" for m in channel.sent if m["chat_id"] == GROUP]


def test_group_stays_quiet_unless_stylist_is_named(client, channel):
    post(client, group_event("see you all at 8!"))
    post(client, group_event("what should I wear to the party?"))
    time.sleep(0.2)
    assert channel.sent == []
    post(client, group_event("Stylist hi"))
    wait_until(lambda: channel.sent)
    assert "❤️ your favourite to vote" in channel.sent[0]["text"]


def test_group_styling_voting_and_winner(client, channel, state):
    # The requester has a private photo; the group run uses it for try-ons.
    post(client, message_event(image_url="https://cdn.linqapp.com/me.png"))
    wait_until(lambda: channel.sent)
    one_to_one_chat = state.store.user_by_phone(PHONE).linq_chat_id

    post(client, group_event("@Stylist, office day under $200"))
    wait_until(lambda: any("When everyone has voted" in t for t in group_texts(channel)))
    sent = group_texts(channel)
    assert sent[0].startswith("On it!")
    assert sent[1].startswith("Here are")
    ballots = [
        m for m in channel.sent if m["chat_id"] == GROUP and "❤️ to vote" in (m["text"] or "")
    ]
    assert len(ballots) >= 2 and all(m.get("image") for m in ballots)  # try-on photos
    assert state.store.user_by_phone(PHONE).linq_chat_id == one_to_one_chat, "1:1 chat kept"

    # Alice and Bob vote look 2; Carol votes look 1, then changes her mind to look 2.
    before = len(channel.sent)
    look1, look2 = ballots_by_look(channel)[1], ballots_by_look(channel)[2]
    for msg, voter in [(look2, "+1111"), (look2, "+2222"), (look1, "+3333"), (look2, "+3333")]:
        post(client, heart(msg, voter))
    time.sleep(0.2)
    assert len(channel.sent) == before, "votes are silent: no reply per heart"
    job_id = state.store.group_jobs[GROUP]
    assert sorted(state.store.tally(job_id).values()) == [3], "one vote per person"

    post(client, group_event("Stylist results"))
    wait_until(lambda: group_texts(channel)[-1].startswith("🏆"))
    winner = group_texts(channel)[-1]
    assert winner.startswith("🏆 Look 2 wins with 3 votes")
    assert "http" in winner, "winner comes with buy links"


def test_group_tie_and_no_votes(client, channel, state):
    post(client, group_event("Stylist results"))
    wait_until(lambda: "nothing to vote on" in (group_texts(channel) or [""])[-1])

    post(client, group_event("Stylist, date night"))
    wait_until(lambda: any("When everyone has voted" in t for t in group_texts(channel)))
    post(client, group_event("Stylist results"))
    wait_until(lambda: "No votes yet" in group_texts(channel)[-1])

    ballots = ballots_by_look(channel)
    post(client, heart(ballots[1], "+1111"))
    post(client, heart(ballots[2], "+2222"))
    time.sleep(0.2)
    post(client, group_event("stylist who won"))
    wait_until(lambda: "tie" in group_texts(channel)[-1])
    assert "Look 1 and Look 2" in group_texts(channel)[-1]


def group_photo_event(text: str | None, phone: str = PHONE) -> dict:
    event = message_event(text, image_url="https://cdn.linqapp.com/me.png", group=True)
    event["data"]["chat"]["id"] = GROUP
    event["data"]["sender_handle"]["handle"] = phone
    return event


def test_replay_of_the_real_group_conversation(client, channel, state):
    """The exact messages a real user sent on 2026-12-12 that Stylist used to ignore."""
    post(client, group_event("Hi"))
    time.sleep(0.15)
    assert channel.sent == [], "plain chat before addressing Stylist stays quiet"

    post(client, group_event("Stylist"))
    wait_until(lambda: group_texts(channel))
    assert "Hi everyone" in group_texts(channel)[0]

    # Follow-ups from the same person, without the name, inside the window:
    post(client, group_photo_event("Give me the looks for the christmas"))
    wait_until(lambda: any("When everyone has voted" in t for t in group_texts(channel)))
    record = state.store.user_by_phone(PHONE)
    assert record.photo_key, "the photo sent to Stylist became their try-on photo"
    assert any(m.get("image") for m in channel.sent), "so the looks come with try-ons"


def test_autocorrected_name_is_understood(client, channel):
    post(client, group_event("Stylish give me my looks"))  # iPhone autocorrect
    wait_until(lambda: any(t.startswith("On it!") for t in group_texts(channel)))


def test_conversation_window_ignores_chatter_and_other_people(client, channel, state):
    post(client, group_event("Stylist hi"))
    wait_until(lambda: group_texts(channel))
    before = len(channel.sent)
    post(client, group_event("lol ok"))  # same person, but not a styling request
    post(client, group_event("look for christmas", phone="+19998887777"))  # someone else
    time.sleep(0.2)
    assert len(channel.sent) == before

    # After the window closes, the same person needs the name again.
    state.store.engaged_until[(GROUP, PHONE)] = 0.0
    post(client, group_event("look for christmas"))
    time.sleep(0.2)
    assert len(channel.sent) == before


def test_photo_alone_sent_to_stylist_is_confirmed(client, channel, state):
    post(client, group_photo_event("Stylist"))
    wait_until(lambda: group_texts(channel))
    assert group_texts(channel)[0].startswith("Got your photo")
    assert state.store.user_by_phone(PHONE).photo_key


def test_unaddressed_group_photos_are_ignored(client, channel, state):
    post(client, group_photo_event(None))  # a random photo in normal chat
    time.sleep(0.2)
    assert channel.sent == []
    assert state.store.user_by_phone(PHONE).photo_key is None
