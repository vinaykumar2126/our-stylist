"""POST /webhooks/linq: verify, de-duplicate, acknowledge fast, process in the background.

Linq (docs checked 2026-12-11, docs.linqapp.com webhooks guide):
  - Standard Webhooks signatures: headers webhook-id, webhook-timestamp, webhook-signature
    ("v1,<base64>" values, space-separated). Signed content: "{id}.{timestamp}.{raw body}",
    HMAC-SHA256 keyed with the base64-decoded secret (after removing "whsec_").
    Reject timestamps older than 5 minutes; compare in constant time.
  - At-least-once delivery: de-duplicate on the envelope's event_id.
  - Linq waits 10 s and retries on 5xx/429/timeouts, NOT on other 4xx.
"""

import base64
import binascii
import hashlib
import hmac
import json
import logging
import time

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import AppState, get_state
from app.imessage import handle_event

log = logging.getLogger("stylist.webhooks")
router = APIRouter()

TOLERANCE_S = 5 * 60


class InvalidSignature(Exception):
    pass


def verify_signature(
    secret: str, headers: dict[str, str], body: bytes, now: float | None = None
) -> None:
    """Raise InvalidSignature unless the request was signed by Linq with `secret`."""
    msg_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signatures = headers.get("webhook-signature")
    if not (msg_id and timestamp and signatures):
        raise InvalidSignature("missing signature headers")
    try:
        sent_at = int(timestamp)
    except ValueError as e:
        raise InvalidSignature("bad timestamp") from e
    if abs((now if now is not None else time.time()) - sent_at) > TOLERANCE_S:
        raise InvalidSignature("timestamp outside tolerance (possible replay)")
    try:
        key = base64.b64decode(secret.removeprefix("whsec_"))
    except binascii.Error as e:
        raise InvalidSignature("webhook secret is not valid base64") from e
    signed = f"{msg_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for candidate in signatures.split():
        version, _, value = candidate.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return
    raise InvalidSignature("no matching signature")


@router.post("/webhooks/linq")
async def linq_webhook(request: Request, state: AppState = Depends(get_state)) -> Response:
    secret = state.settings.linq_webhook_secret
    if not secret or state.messaging is None:
        # 503 makes Linq retry for up to an hour, so events survive a short misconfiguration.
        return Response(status_code=503)
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        verify_signature(secret, headers, body)
    except InvalidSignature as e:
        log.warning("rejected Linq webhook: %s", e)
        return Response(status_code=401)  # 4xx: Linq won't retry a forged/stale request

    try:
        event = json.loads(body)
    except json.JSONDecodeError:
        return Response(status_code=400)
    event_id = event.get("event_id")
    if event_id and not state.store.mark_event_processed(event_id):
        return Response(status_code=200)  # a retry of something we already handled

    state.spawn(handle_event(state, event))  # respond now; Linq only waits 10 s
    return Response(status_code=200)
