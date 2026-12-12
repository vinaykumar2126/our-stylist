"""Roast My Closet, as conversation steps (mixed into Flow; uses its say/download/state).

add to closet + 📷 per piece  -> each piece recognized in the background, then "Added ✅ ..."
done                          -> closet summary
my closet / remove 2 from closet / item 2 is black jeans
mix and match for <occasion>  -> 3 outfits from the user's OWN pieces (no shopping)
roast my outfit + 📷          -> a playful, kind verdict on what they're wearing
"""

import logging
import re
import time
import uuid

from app import closet
from app.conversation.intents import ITEM_IS, Intent
from app.providers.errors import AllProvidersFailed
from app.services import PhotoError, ingest_image
from app.store import ClosetRecord

log = logging.getLogger("stylist.closet_flow")

CLOSET_MODE_S = 10 * 60
_IT_IS = re.compile(r"^(it'?s|that'?s|this is)\s+(an?\s+)?", re.I)


def _count(n: int) -> str:
    return f"{n} piece{'s' if n != 1 else ''}"


class ClosetSteps:
    # --- routing ---------------------------------------------------------------------------

    async def route_closet_photo(self, intent: Intent, photo_part: dict, text: str) -> bool:
        """True if this photo was a closet piece or an outfit to roast (handled here)."""
        if intent.kind == "roast" or (self.convo.awaiting_roast and intent.kind != "add_to_closet"):
            occasion = closet.find_occasion(text) if intent.kind == "roast" else None
            await self._roast_photo(photo_part, occasion or self.convo.roast_occasion)
            return True
        loose = intent.kind in ("unknown", "greet", "closet_done", "add_to_closet")
        if intent.kind == "add_to_closet" or (self.convo.in_closet_mode() and loose):
            self.convo.closet_until = time.time() + CLOSET_MODE_S
            await self._add_piece(photo_part)
            return True
        return False

    async def maybe_label(self, intent: Intent, text: str) -> bool:
        """'item 2 is black jeans', or naming the piece we couldn't recognize. True if handled."""
        if intent.kind == "label":
            return await self._label_numbered(text)
        commands = {"unknown", "occasion", "details", "greet"}
        pending = (
            self._piece(self.convo.awaiting_label_id) if self.convo.awaiting_label_id else None
        )
        if pending and intent.kind in commands and closet.label(pending, text):
            self.convo.awaiting_label_id = None
            await self.say(f"Got it ✅ {closet.item_name(pending)} ({pending.tags.category}).")
            return True
        # "it's a skirt" right after adding a piece: correct the last one.
        if self.convo.in_closet_mode() and _IT_IS.match(text) and intent.kind in commands:
            pieces = self.state.store.closet(self.record.user.id)
            if pieces and closet.label(pieces[-1], text):
                await self.say(
                    f"Fixed ✅ {closet.item_name(pieces[-1])} ({pieces[-1].tags.category})."
                )
                return True
        return False

    # --- building the closet -------------------------------------------------------------------

    async def _on_add_to_closet(self, intent: Intent, got_photo: bool) -> None:
        self.convo.closet_until = time.time() + CLOSET_MODE_S
        await self.say(
            "Let's build your closet 👕 Send a photo of each piece, one per photo (shirt, jeans, "
            'shoes…), laid flat or on a hanger. Say "done" when you\'re finished.'
        )

    async def _add_piece(self, photo_part: dict) -> None:
        raw = await self.download(photo_part)
        if raw is None:
            return
        try:
            await closet.add_item(self.state, self.record, raw, on_done=self._piece_recognized)
        except PhotoError as e:
            await self.say(e.message)

    async def _piece_recognized(self, item: ClosetRecord) -> None:
        n = len(self.state.store.closet(self.record.user.id))
        if item.status == "ready":
            await self.say(
                f"Added ✅ {closet.item_name(item)} ({item.tags.category}). {_count(n)}."
            )
        else:
            self.convo.awaiting_label_id = item.id
            await self.say(
                'I couldn\'t tell what that piece is 🤔 What is it? (e.g. "black jeans")'
            )

    async def _on_closet_done(self, intent: Intent, got_photo: bool) -> None:
        if not self.convo.in_closet_mode():
            await self.say(self._next_step_hint())
            return
        self.convo.closet_until = 0.0
        pieces = self.state.store.closet(self.record.user.id)
        await self.say(
            f"Your closet: {_count(len(pieces))} 👕 "
            'Try "mix and match for a dinner date", or "my closet" to see them.'
        )

    async def _on_show_closet(self, intent: Intent, got_photo: bool) -> None:
        pieces = self.state.store.closet(self.record.user.id)
        if not pieces:
            await self.say('Your closet is empty. Say "add to closet" and send a photo per piece.')
            return
        lines = [f"Your closet ({_count(len(pieces))}):"]
        for n, item in enumerate(pieces, 1):
            status = {"tagging": " (recognizing…)", "failed": " (what is it?)"}.get(item.status, "")
            label = f"{closet.item_name(item)} ({item.tags.category})" if item.tags else "Piece"
            lines.append(f"{n}. {label}{status}")
        lines.append('\nFix one with "item 2 is black jeans", or "remove 2 from closet".')
        await self.say("\n".join(lines))

    async def _on_remove_from_closet(self, intent: Intent, got_photo: bool) -> None:
        pieces = self.state.store.closet(self.record.user.id)
        chosen = [pieces[n - 1] for n in intent.numbers if 1 <= n <= len(pieces)]
        if not chosen:
            await self.say('Which piece? Say "my closet" to see the numbers.')
            return
        for item in chosen:
            closet.remove_item(self.state, self.record, item)
        names = ", ".join(closet.item_name(i) for i in chosen)
        await self.say(f"Removed {names}. {_count(len(pieces))} left.")

    async def _on_label(self, intent: Intent, got_photo: bool) -> None:
        await self._label_numbered(intent.text)

    async def _label_numbered(self, text: str) -> bool:
        match = ITEM_IS.match(text.strip())
        pieces = self.state.store.closet(self.record.user.id)
        if not match or not 1 <= int(match.group(1)) <= len(pieces):
            await self.say('Which piece? Say "my closet" to see the numbers.')
            return True
        item = pieces[int(match.group(1)) - 1]
        if closet.label(item, match.group(2)):
            await self.say(f"Updated ✅ {closet.item_name(item)} ({item.tags.category}).")
        else:
            await self.say('Hmm, what kind of piece is it? (e.g. "black jeans", "red dress")')
        return True

    def _piece(self, item_id: str) -> ClosetRecord | None:
        return next(
            (i for i in self.state.store.closet(self.record.user.id) if i.id == item_id), None
        )

    # --- mix & match ------------------------------------------------------------------------

    async def _on_mix(self, intent: Intent, got_photo: bool) -> None:
        occasion = closet.find_occasion(intent.text) or intent.occasion or self.convo.occasion
        if not occasion:
            await self.say('For what occasion? e.g. "mix and match for a dinner date"')
            return
        if not closet.can_mix(self.state, self.record):
            tagging = any(
                i.status == "tagging" for i in self.state.store.closet(self.record.user.id)
            )
            await self.say(
                "Still recognizing your pieces, give me a few seconds and ask again ⏳"
                if tagging
                else "I need at least a top and a bottom (or a dress) in your closet. "
                'Say "add to closet" and send a photo of each piece.'
            )
            return
        await self.say(f"Putting outfits together from your closet for {occasion}… 👗")
        await self.channel.start_typing(self.chat_id)
        self.state.spawn(self._run_mix(occasion))

    async def _run_mix(self, occasion: str) -> None:
        combos = await closet.mix(self.state, self.record, occasion)
        if not combos:
            await self.say(
                "I couldn't build a full outfit from your closet for that. Add more pieces?"
            )
            return
        lines = [f"From your closet, for {occasion}:"]
        for n, combo in enumerate(combos, 1):
            names = " + ".join(closet.item_name(i) for i in combo.items)
            score = f" · ⭐ {combo.score}" if combo.score is not None else ""
            lines.append(f"{n}. {names}{score}\n   {combo.reason}")
        await self.say("\n".join(lines))

    # --- roast ------------------------------------------------------------------------------

    async def _on_roast(self, intent: Intent, got_photo: bool) -> None:
        self.convo.awaiting_roast = True
        self.convo.roast_occasion = closet.find_occasion(intent.text) or intent.occasion
        await self.say("Roast mode 🔥 Send me a photo of the outfit you're wearing.")

    async def _roast_photo(self, photo_part: dict, occasion: str | None) -> None:
        self.convo.awaiting_roast, self.convo.roast_occasion = False, None
        raw = await self.download(photo_part)
        if raw is None:
            return
        try:
            data, ext = await ingest_image(self.state, raw)
        except PhotoError as e:
            await self.say(e.message)
            return
        key = f"roasts/{self.record.user.id}/{uuid.uuid4().hex}.{ext}"
        self.state.storage.save(key, data)
        await self.say("Roasting… 🔥")
        await self.channel.start_typing(self.chat_id)
        self.state.spawn(self._run_roast(key, occasion))

    async def _run_roast(self, key: str, occasion: str | None) -> None:
        try:
            result = await closet.roast(
                self.state, str(self.state.storage.local_path(key)), occasion
            )
        except AllProvidersFailed:
            await self.say("My roast oven is cold right now 🥶 Try again in a minute.")
            return
        finally:
            self.state.storage.delete(key)  # the outfit photo isn't kept after the roast
        where = f" for {occasion}" if occasion else ""
        await self.say(
            f"🔥 Roast{where}: ⭐ {result.score}/10\n{result.reason}\nFix: {result.one_fix}"
        )
