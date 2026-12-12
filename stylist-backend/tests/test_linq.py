"""Linq (iMessage) plumbing: signatures, the webhook endpoint, group gating, the HTTP client.

The conversation itself is tested in test_conversation.py.
"""

import base64
import json
import time

import httpx
import pytest

from app.providers.errors import ProviderError, ProviderRejected
from app.providers.messaging.linq import LinqChannel
from app.webhooks import InvalidSignature, verify_signature
from tests.linq_helpers import (
    CHAT,
    GROUP,
    PHONE,
    SECRET,
    group_event,
    message_event,
    post,
    sign,
    texts,
    wait_until,
)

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


# --- webhook endpoint ---------------------------------------------------------------------


def test_webhook_is_disabled_without_a_secret(linq_client, linq_state):
    linq_state.settings.linq_webhook_secret = ""
    assert post(linq_client, message_event("hi")).status_code == 503


def test_forged_webhook_is_rejected(linq_client, channel):
    forged = "whsec_" + base64.b64encode(b"attacker-guess").decode()
    assert post(linq_client, message_event("hi"), secret=forged).status_code == 401
    time.sleep(0.1)
    assert channel.sent == []


def test_retries_are_handled_once(linq_client, channel):
    event = message_event("hi", event_id="evt-1")
    assert post(linq_client, event).status_code == 200
    assert post(linq_client, event).status_code == 200  # Linq retry: same event_id
    wait_until(lambda: len(channel.sent) >= 1)
    time.sleep(0.1)
    assert len(channel.sent) == 1


def test_own_messages_are_ignored(linq_client, channel):
    post(linq_client, message_event("hi", is_me=True))
    time.sleep(0.2)
    assert channel.sent == [], "replying to ourselves would loop forever"


# --- group gating: speak only when addressed --------------------------------------------------


def test_group_stays_quiet_unless_stylist_is_named(linq_client, channel):
    post(linq_client, group_event("see you all at 8!"))
    post(linq_client, group_event("what should I wear to the party?"))
    time.sleep(0.2)
    assert channel.sent == []


def test_conversation_window_ignores_chatter_and_other_people(linq_client, channel, linq_state):
    post(linq_client, group_event("Stylist hi"))
    wait_until(lambda: texts(channel, GROUP))
    before = len(channel.sent)
    post(linq_client, group_event("lol ok"))  # same person, but nothing for Stylist
    post(linq_client, group_event("look for christmas", phone="+19998887777"))  # someone else
    time.sleep(0.2)
    assert len(channel.sent) == before

    # After the window closes, the same person needs the name again.
    linq_state.store.engaged_until[(GROUP, PHONE)] = 0.0
    post(linq_client, group_event("look for christmas"))
    time.sleep(0.2)
    assert len(channel.sent) == before


def test_unaddressed_group_photos_are_ignored(linq_client, channel, linq_state):
    post(linq_client, group_event(None, photo=True))  # a random photo in normal chat
    time.sleep(0.2)
    assert channel.sent == []
    assert linq_state.store.user_by_phone(PHONE).photo_key is None


# --- the real Linq HTTP client, against a mock transport ------------------------------------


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
    def handler(status):
        return httpx.MockTransport(lambda r: httpx.Response(status, json={"error": "x"}))

    with pytest.raises(ProviderRejected):
        await LinqChannel("t", "https://x", transport=handler(400)).send_text(CHAT, "hi")
    with pytest.raises(ProviderError):
        await LinqChannel("t", "https://x", transport=handler(500)).send_text(CHAT, "hi")
