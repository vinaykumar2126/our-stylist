"""iMessage conversations (via Linq): photo onboarding, styling requests, saving looks.

Event payloads follow Linq's webhook_version 2026-02-03 (docs checked 2026-12-11). Parsing is
defensive (`.get` everywhere): an unexpected payload is logged and ignored, never crashes.
"""

import logging
import re

from app.api.schemas import Job, Look, Money
from app.jobs import run_style_job, start_job
from app.providers.errors import ProviderError
from app.services import MAX_PHOTO_BYTES, PhotoError, delete_photo, save_look, store_photo
from app.store import UserRecord

log = logging.getLogger("stylist.imessage")

ONBOARDING = (
    "Hi! I'm Stylist 👋 Tell me the occasion and I'll pick outfits, show you wearing them, "
    "and give you buy links.\n\n"
    "First, text me one full-body photo (ask a friend to take it from a few steps back, "
    "2× zoom, arms relaxed). I'll keep it ready for any event."
)
GREETINGS = {"hi", "hello", "hey", "start", "help", "hola", "yo"}
SAVE = re.compile(r"^\s*save(?:\s+(?:look\s*)?#?(\d))?(?:\s+this)?\s*[.!]*\s*$", re.I)
DELETE_PHOTO = re.compile(r"^\s*delete\s+my\s+photo\s*[.!]*\s*$", re.I)


def money(m: Money) -> str:
    return f"${m.amount_cents / 100:,.2f}"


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


# --- inbound messages ---------------------------------------------------------------


async def _on_message(state, data: dict) -> None:
    sender = data.get("sender_handle") or {}
    chat = data.get("chat") or {}
    # Never answer our own messages: replying to ourselves would loop forever.
    if sender.get("is_me") or data.get("direction", "inbound") != "inbound":
        return
    if chat.get("is_group"):
        return  # group chats (friends voting) come in Version 2
    phone, chat_id = sender.get("handle"), chat.get("id")
    if not phone or not chat_id:
        log.warning("message.received without sender or chat id; ignored")
        return

    record = state.store.user_by_phone(phone)
    record.linq_chat_id = chat_id
    channel = state.messaging
    parts = data.get("parts") or []
    text = " ".join(p.get("value", "") for p in parts if p.get("type") == "text").strip()
    images = [
        p
        for p in parts
        if p.get("type") == "media" and str(p.get("mime_type", "image/")).startswith("image/")
    ]

    if images:
        if not await _save_photo(state, record, chat_id, images[0]):
            return
        if not text:
            await channel.send_text(
                chat_id,
                "Got your photo ✅ Now tell me the occasion, e.g. "
                '"Christmas party Saturday, cozy, under $100".',
            )
            return

    if not text:
        return
    if DELETE_PHOTO.match(text):
        deleted = delete_photo(state, record)
        await channel.send_text(
            chat_id, "Done: your photo is deleted." if deleted else "I don't have a photo of you."
        )
        return
    if match := SAVE.match(text):
        await _save_from_text(state, record, chat_id, match.group(1))
        return
    if text.lower().strip(" !.") in GREETINGS:
        await channel.send_text(chat_id, ONBOARDING)
        return
    await _start_styling(state, record, chat_id, text)


async def _save_photo(state, record: UserRecord, chat_id: str, part: dict) -> bool:
    channel = state.messaging
    try:
        raw = await channel.download(part.get("url", ""), MAX_PHOTO_BYTES + 1)
        await store_photo(state, record, raw)
        return True
    except PhotoError as e:
        await channel.send_text(chat_id, e.message)
    except ProviderError:
        await channel.send_text(chat_id, "I couldn't download that photo. Could you send it again?")
    return False


async def _start_styling(state, record: UserRecord, chat_id: str, text: str) -> None:
    channel = state.messaging
    if state.store.active_job(record.user.id):
        await channel.send_text(chat_id, "Still working on your last request!")
        return
    job = start_job(state, record, text)
    await channel.send_text(chat_id, job.message)  # the "< 2 seconds" acknowledgement
    await channel.start_typing(chat_id)
    state.spawn(run_style_job(state, record, job, IMessageListener(state, record, chat_id)))


async def _save_from_text(state, record: UserRecord, chat_id: str, number: str | None) -> None:
    job = state.store.latest_job(record.user.id)
    looks = job.looks if job else []
    if not looks:
        await state.messaging.send_text(
            chat_id, "There's no look to save yet. Tell me an occasion!"
        )
        return
    if number is None:
        look = state.store.last_delivered_look(record.user.id) or looks[0]
    elif 1 <= int(number) <= len(looks):
        look = looks[int(number) - 1]
    else:
        await state.messaging.send_text(chat_id, f'I only sent {len(looks)} looks. Try "save 1".')
        return
    await _confirm_saved(state, record, chat_id, look)


async def _confirm_saved(state, record: UserRecord, chat_id: str, look: Look) -> None:
    save_look(state, record, look)
    cart_total = sum(i.product.price.amount_cents for i in state.store.cart_items(record.user.id))
    await state.messaging.send_text(
        chat_id,
        f'Saved ❤️ "{look.title}" to My looks and added its items to your cart '
        f"(cart total {money(Money(amount_cents=cart_total))}).",
    )


# --- reactions ----------------------------------------------------------------------


async def _on_reaction(state, data: dict) -> None:
    if data.get("is_from_me"):
        return
    is_heart = data.get("reaction_type") == "love" or (
        data.get("reaction_type") == "custom"
        and str(data.get("custom_emoji") or "").startswith("❤")
    )
    if not is_heart:
        return
    target = state.store.look_for_message(data.get("message_id", ""))
    if target is None:
        return  # a heart on some other message
    user_id, look_id = target
    record = state.store.users.get(user_id)
    look = state.store.find_look(user_id, look_id) if record else None
    chat_id = data.get("chat_id") or (record.linq_chat_id if record else None)
    if record and look and chat_id:
        await _confirm_saved(state, record, chat_id, look)


# --- outbound: the styling job, as iMessages ------------------------------------------


class IMessageListener:
    """Turns pipeline progress into texts and try-on photos (brief 3, steps 4-5)."""

    def __init__(self, state, record: UserRecord, chat_id: str):
        self.state, self.record, self.chat_id = state, record, chat_id
        self.channel = state.messaging

    async def on_outfits(self, job: Job) -> None:
        lines = [f"Here are {len(job.looks)} looks for you:"]
        for n, look in enumerate(job.looks, 1):
            lines.append(f"\n{n}. {look.title}: {money(look.total)} total")
            for item in look.items:
                lines.append(f"   • {item.name} ({item.store}) {money(item.price)}: {item.buy_url}")
        if self.record.photo_key:
            lines.append("\nTry-on photos coming up!")
        await self.channel.send_text(self.chat_id, "\n".join(lines))

    async def on_look_ready(self, job: Job, look: Look) -> None:
        n = job.looks.index(look) + 1

        def caption(save_hint: str) -> str:
            lines = [f"Look {n}: {look.title} ({money(look.total)})"]
            if look.critic.status == "ready":
                lines.append(f"⭐ {look.critic.score}/10 · {look.critic.reason}")
                lines.append(f"Fix: {look.critic.one_fix}")
            lines.append(save_hint)
            return "\n".join(lines)

        if look.tryon.status == "ready" and look.tryon.image_url:
            try:
                sent = await self.channel.send_image(
                    self.chat_id, look.tryon.image_url, caption("❤️ this photo to save it")
                )
                if sent.message_id:
                    self.state.store.remember_look_message(
                        sent.message_id, self.record.user.id, look.id
                    )
                self.state.store.mark_delivered(self.record.user.id, look.id)
                return
            except ProviderError:
                log.warning("couldn't send try-on image for look %s; sending text", look.id)
        if look.critic.status == "ready" or look.tryon.status == "ready":
            await self.channel.send_text(self.chat_id, caption(f'Reply "save {n}" to save it'))
            self.state.store.mark_delivered(self.record.user.id, look.id)

    async def on_finished(self, job: Job) -> None:
        if job.status == "failed":
            await self.channel.send_text(self.chat_id, job.message)
            return
        tip = (
            ""
            if self.record.photo_key
            else "\n\nTip: text me one full-body photo and I'll show you wearing every look."
        )
        await self.channel.send_text(
            self.chat_id,
            f'That\'s all {len(job.looks)}! ❤️ a photo or reply "save 2" to save a look '
            f"and add it to your cart.{tip}",
        )
