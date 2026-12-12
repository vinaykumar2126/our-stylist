"""iMessage via Linq: turn webhook events into conversation steps (app/conversation/flow.py).

This module only reads events: who sent what, in which chat, with which photo, and (in groups)
whether Stylist was addressed. The conversation itself lives in the flow.

Event payloads follow Linq's webhook_version 2026-02-03 (docs checked 2026-12-11). Parsing is
defensive (`.get` everywhere): an unexpected payload is logged and ignored, never crashes.
"""

import logging
import re

from app.conversation.flow import Flow

log = logging.getLogger("stylist.imessage")

# "Stylish" too: iPhone autocorrect turns "Stylist" into it all the time.
MENTION = re.compile(r"(?<![\w])@?styli(?:st|sh)\b[\s,:!.\-]*", re.I)
# After someone addresses Stylist in a group, their follow-ups count for this long.
CONVERSATION_WINDOW_S = 5 * 60


async def handle_event(state, event: dict) -> None:
    """Entry point from the webhook (runs in the background)."""
    try:
        kind = event.get("event_type")
        data = event.get("data") or {}
        if kind == "message.received":
            await _on_message(state, data)
        elif kind == "reaction.added":
            await _on_reaction(state, data)
    except Exception:
        log.exception("failed to handle Linq event %s", event.get("event_type"))


def _text_and_photo(data: dict) -> tuple[str, dict | None]:
    parts = data.get("parts") or []
    text = " ".join(p.get("value", "") for p in parts if p.get("type") == "text").strip()
    photo = next(
        (
            p
            for p in parts
            if p.get("type") == "media" and str(p.get("mime_type", "image/")).startswith("image/")
        ),
        None,
    )
    return text, photo


async def _on_message(state, data: dict) -> None:
    sender = data.get("sender_handle") or {}
    chat = data.get("chat") or {}
    # Never answer our own messages: replying to ourselves would loop forever.
    if sender.get("is_me") or data.get("direction", "inbound") != "inbound":
        return
    phone, chat_id = sender.get("handle"), chat.get("id")
    if not phone or not chat_id:
        log.warning("message.received without sender or chat id; ignored")
        return
    text, photo = _text_and_photo(data)
    if not text and photo is None:
        return

    record = state.store.user_by_phone(phone)
    if not chat.get("is_group"):
        record.linq_chat_id = chat_id
        convo = state.store.conversation(chat_id, record.user.id)
        await Flow(state, convo, record).handle(text, photo)
        return

    # Group: speak only when addressed by name, or when someone already talking to Stylist
    # follows up with something clearly for it (the flow ignores unclear messages: quiet=True).
    named = bool(text) and _mentions_stylist(data, text, chat)
    if not (named or state.store.is_engaged(chat_id, phone)):
        return
    state.store.engage(chat_id, phone, CONVERSATION_WINDOW_S)
    convo = state.store.conversation(chat_id, record.user.id, phone=phone, is_group=True)
    request = MENTION.sub(" ", text).strip(" ,.!?") if named else text
    await Flow(state, convo, record).handle(request, photo, quiet=not named)


def _mentions_stylist(data: dict, text: str, chat: dict) -> bool:
    """Addressed by name ("Stylist, ..." / "@Stylist") or via an iMessage mention."""
    if MENTION.search(text):
        return True
    owner = chat.get("owner_handle")
    for part in data.get("parts") or []:
        mention = part.get("mention")
        if isinstance(mention, dict) and (
            mention.get("is_me") or (owner and mention.get("handle") == owner)
        ):
            return True
    return False


# --- reactions: 1:1 ❤️ = favourite, group ❤️ = vote ---------------------------------------


def _reactor(data: dict) -> str | None:
    """Who reacted (phone/email). Linq sends `from` and/or `from_handle`."""
    handle = data.get("from_handle")
    if isinstance(handle, dict):
        handle = handle.get("handle")
    return handle or data.get("from")


async def _on_reaction(state, data: dict) -> None:
    if data.get("is_from_me"):
        return
    is_heart = data.get("reaction_type") == "love" or (
        data.get("reaction_type") == "custom"
        and str(data.get("custom_emoji") or "").startswith("❤")
    )
    if not is_heart:
        return
    message_id = data.get("message_id", "")
    # Group ballot: a quiet vote (no reply per heart; "Stylist results" announces the winner).
    voter = _reactor(data)
    if voter and state.store.record_vote(message_id, voter):
        return
    # 1:1: a heart on a try-on photo makes that look the favourite.
    target = state.store.look_for_message(message_id)
    if target is None:
        return  # a heart on some other message
    user_id, look_id = target
    record = state.store.users.get(user_id)
    convo = state.store.conversations.get(data.get("chat_id") or "")
    job = state.store.job_by_id(convo.job_id or "") if convo else None
    if record is None or convo is None or job is None:
        return
    numbers = [n for n, look in enumerate(job.looks, 1) if look.id == look_id]
    if numbers:
        await Flow(state, convo, record).pick(numbers, header="❤️ Great choice!")
