"""The styling conversation, step by step (channel-agnostic; iMessage calls it today).

  start         "What's the occasion? Budget? Style?"
  need_details  asked once for budget/style ("skip" allowed)
  proposed      3 short outfit ideas, no links; waiting for a photo + which looks to try
  trying        try-ons + Critic running for the chosen looks
  reviewed      try-on photos are out; pick a favourite -> links, add to cart, event photo

In a group, each person has their own conversation, and the try-on photos are ballots: friends'
hearts are votes and "Stylist results" makes the winner the pick.
"""

import logging

from app.api.schemas import Job, Look, Money
from app.conversation.closet_flow import ClosetSteps
from app.conversation.intents import Intent, understand
from app.jobs import finish_looks, plan_outfits, scene_look, scene_slots, start_job
from app.providers.errors import ProviderError
from app.services import MAX_PHOTO_BYTES, PhotoError, delete_photo, save_look, store_photo
from app.store import Conversation, UserRecord

log = logging.getLogger("stylist.flow")

WELCOME = (
    "Hi! I'm Stylist 👋 What's the occasion?\n"
    "Tell me the event, your budget and the vibe, e.g. "
    '"Christmas party Saturday, cozy, under $100".'
)
GROUP_WELCOME = (
    "Hi everyone 👋 I'm Stylist. Ask me like \"Stylist, Christmas party Saturday, cozy, "
    "under $100\" and I'll suggest outfits, try them on whoever asked, and you all ❤️ to vote. "
    'Say "Stylist results" to see the winner.'
)
HELP = (
    "Here's how it works:\n"
    "1. Tell me the occasion, budget and vibe\n"
    "2. I suggest 3 outfits\n"
    '3. Send a full-body photo and say which to try ("1 and 3" or "all")\n'
    '4. Pick your favourite for buy links, "add to cart", or "show me at the party"\n'
    "\nYour own clothes:\n"
    '• "add to closet" + a photo of each piece, then "mix and match for a dinner date"\n'
    '• "roast my outfit" + a photo of what you\'re wearing\n'
    'Anytime: "start over", "my cart", "my closet", "delete my photo".'
)


def money(m: Money | int) -> str:
    cents = m if isinstance(m, int) else m.amount_cents
    return f"${cents / 100:,.2f}"


class Flow(ClosetSteps):
    """One incoming message, handled in the context of its conversation."""

    def __init__(self, state, convo: Conversation, record: UserRecord):
        self.state, self.convo, self.record = state, convo, record
        self.channel = state.messaging
        self.chat_id = convo.chat_id

    # --- entry point ---------------------------------------------------------------

    async def handle(self, text: str, photo_part: dict | None = None, quiet: bool = False) -> None:
        """`quiet=True` (group follow-ups not addressed by name): ignore anything unclear."""
        intent = understand(text, self.convo.phase)
        if photo_part is not None:
            # What is this photo? A closet piece, an outfit to roast, or the try-on photo.
            if await self.route_closet_photo(intent, photo_part, text):
                return
            if not await self._save_photo(photo_part):
                return
        elif await self.maybe_label(intent, text):
            return  # the user named a closet piece
        if quiet and intent.kind in ("unknown", "greet") and photo_part is None:
            return
        handler = getattr(self, f"_on_{intent.kind}")
        await handler(intent, got_photo=photo_part is not None)

    async def say(self, text: str) -> None:
        await self.channel.send_text(self.chat_id, text)

    # --- global commands -------------------------------------------------------------

    async def _on_greet(self, intent: Intent, got_photo: bool) -> None:
        if got_photo:
            await self._after_photo()
        elif self.convo.phase in ("start", "need_details"):
            await self.say(GROUP_WELCOME if self.convo.is_group else WELCOME)
        else:
            await self.say(self._next_step_hint())

    async def _on_help(self, intent: Intent, got_photo: bool) -> None:
        await self.say(HELP)

    async def _on_start_over(self, intent: Intent, got_photo: bool) -> None:
        self.convo.reset()
        await self.say("Fresh start ✨ What's the occasion? Tell me the event, budget and vibe.")

    async def _on_delete_photo(self, intent: Intent, got_photo: bool) -> None:
        deleted = delete_photo(self.state, self.record)
        await self.say(
            "Done: your photo is deleted." if deleted else "I don't have a photo of you."
        )

    async def _on_cart(self, intent: Intent, got_photo: bool) -> None:
        await self.say(self._cart_summary())
        await self._send_cart_link()

    async def _on_results(self, intent: Intent, got_photo: bool) -> None:
        if self.convo.is_group:
            await announce_winner(self.state, self.chat_id)
        else:
            await self.say(self._next_step_hint())

    # --- gathering the request -----------------------------------------------------------

    async def _on_occasion(self, intent: Intent, got_photo: bool) -> None:
        if self.convo.phase not in ("start", "need_details"):
            self.convo.reset()  # a new occasion mid-flow starts a new request
        self.convo.occasion = intent.occasion or intent.style or intent.text
        self._merge_details(intent)
        await self._ask_details_or_propose()

    async def _on_details(self, intent: Intent, got_photo: bool) -> None:
        if self.convo.phase in ("proposed", "reviewed"):
            # "something cheaper" / "more formal": refine and re-propose for the same occasion
            self._merge_details(intent, replace=True)
            await self._propose()
            return
        self._merge_details(intent)
        if not self.convo.occasion:
            await self.say("Love it. And what's the occasion?")
            self.convo.asked_details = True
            return
        await self._propose()

    async def _on_skip(self, intent: Intent, got_photo: bool) -> None:
        if self.convo.occasion:
            await self._propose()
        else:
            await self.say(WELCOME)

    def _merge_details(self, intent: Intent, replace: bool = False) -> None:
        if intent.budget_cents is not None:
            self.convo.budget_cents = intent.budget_cents
        if intent.style and intent.style != self.convo.occasion:
            self.convo.style = (
                intent.style
                if replace or not self.convo.style
                else f"{self.convo.style}, {intent.style}"
            )

    async def _ask_details_or_propose(self) -> None:
        missing = self.convo.budget_cents is None and not self.convo.style
        if missing and not self.convo.asked_details:
            self.convo.asked_details, self.convo.phase = True, "need_details"
            await self.say(
                f"Got it: {self.convo.occasion} 🎉 Any budget or style? "
                '(e.g. "cozy, under $100", or reply "skip")'
            )
            return
        await self._propose()

    # --- proposing outfits (text only, no links) -------------------------------------------

    async def _propose(self) -> None:
        c = self.convo
        request = " ".join(filter(None, [c.occasion, c.style]))
        job = start_job(self.state, self.record, request)
        if not plan_outfits(self.state, job, c.budget_cents):
            c.phase = "need_details"
            await self.say(
                "I couldn't find outfits for that in my catalog yet. "
                'Try a different budget or vibe, or "start over".'
            )
            return
        job.status = "done"  # ideas are ready; try-ons run when the user picks
        c.job_id, c.phase, c.wanted, c.picked = job.id, "proposed", [], []
        if c.is_group:
            self.state.store.group_jobs[c.chat_id] = job.id

        budget = f" under {money(c.budget_cents)}" if c.budget_cents else ""
        lines = [f"Here are {len(job.looks)} outfit ideas for your {c.occasion}{budget}:"]
        for n, look in enumerate(job.looks, 1):
            names = " + ".join(item.name for item in look.items)
            lines.append(f"{n}. {names} · {money(look.total)}")
        lines.append("")
        if self.record.photo_key:
            lines.append('Which should I try on you? Reply "all" or e.g. "1 and 3".')
        else:
            lines.append(
                "Want to see yourself in them? Send a full-body photo and tell me which "
                'to try ("all" or e.g. "1 and 3").'
            )
        await self.say("\n".join(lines))

    # --- try-ons for the chosen looks ------------------------------------------------------

    async def _on_try(self, intent: Intent, got_photo: bool) -> None:
        job = self._job()
        if job is None or self.convo.phase not in ("proposed", "reviewed"):
            await self.say(self._next_step_hint())
            return
        numbers = self._valid_numbers(intent, job)
        if not numbers:
            await self.say(
                f'I have looks 1–{len(job.looks)}. Which ones? ("all" or e.g. "1 and 3")'
            )
            return
        self.convo.wanted = numbers
        if not self.record.photo_key:
            which = _list_numbers(numbers)
            await self.say(f"Send me a full-body photo and I'll dress you in {which} 📸")
            return
        await self._start_tryons(job, numbers)

    async def _after_photo(self) -> None:
        """A photo arrived on its own: continue wherever the conversation is."""
        job = self._job()
        if self.convo.phase == "proposed" and job and self.convo.wanted:
            await self._start_tryons(job, self.convo.wanted)
        elif self.convo.phase == "proposed":
            await self.say(
                'Got your photo ✅ Which looks should I try on you? ("all" or e.g. "1 and 3")'
            )
        elif self.convo.phase == "reviewed" and job:
            await self.say('Got your new photo ✅ Say "try all" to redo the try-ons with it.')
        else:
            await self.say("Got your photo ✅ Now tell me the occasion, budget and vibe.")

    async def _start_tryons(self, job: Job, numbers: list[int]) -> None:
        c = self.convo
        looks = [job.looks[n - 1] for n in numbers]
        c.phase, c.wanted = "trying", []
        await self.say(
            f"Creating your try-ons for {_list_numbers(numbers)}… about 20 seconds each 📸"
        )
        await self.channel.start_typing(self.chat_id)
        self.state.spawn(self._run_tryons(job, looks))

    async def _run_tryons(self, job: Job, looks: list[Look]) -> None:
        async def deliver(look: Look) -> None:
            await self._send_tryon(job, look)

        try:
            await finish_looks(self.state, self.record, job, looks, deliver)
        except Exception:
            log.exception("try-ons failed for job %s", job.id)
        self.convo.phase = "reviewed"
        if self.convo.is_group:
            await self.say(
                '❤️ your favourite to vote! When everyone has voted, say "Stylist results".'
            )
        else:
            await self.say(
                "Which one's your favourite? Reply with its number for buy links, "
                f'"add 2 to cart", or "show me at the {self.convo.occasion or "event"}".'
            )

    async def _send_tryon(self, job: Job, look: Look) -> None:
        n = job.looks.index(look) + 1
        lines = [f"Look {n}: {look.title} ({money(look.total)})"]
        if look.critic.status == "ready":
            lines.append(f"⭐ {look.critic.score}/10 · {look.critic.reason}")
            if not self.convo.is_group:
                lines.append(f"Fix: {look.critic.one_fix}")
        lines.append(
            "❤️ to vote for this one" if self.convo.is_group else "❤️ if it's your favourite"
        )
        caption = "\n".join(lines)

        sent = None
        if look.tryon.status == "ready" and look.tryon.image_url:
            try:
                sent = await self.channel.send_image(self.chat_id, look.tryon.image_url, caption)
            except ProviderError:
                log.warning("couldn't send try-on image for look %s; sending text", look.id)
        if sent is None:
            note = (
                "I couldn't create a try-on photo for this one."
                if look.tryon.status != "ready"
                else ""
            )
            sent = await self.channel.send_text(self.chat_id, f"{caption}\n{note}".strip())
        if sent.message_id:
            store = self.state.store
            if self.convo.is_group:
                store.remember_vote_message(sent.message_id, job.id, look.id)
            else:
                store.remember_look_message(sent.message_id, self.record.user.id, look.id)

    # --- choosing a favourite: links, cart ------------------------------------------------

    async def _on_pick(self, intent: Intent, got_photo: bool) -> None:
        job = self._job()
        numbers = self._valid_numbers(intent, job) if job else []
        if not numbers:
            await self.say(self._next_step_hint())
            return
        await self.pick(numbers)

    async def pick(self, numbers: list[int], header: str | None = None) -> None:
        """Make `numbers` the favourite(s) and share their buy links (no cart change yet)."""
        job = self._job()
        if job is None:
            return
        self.convo.picked, self.convo.phase = numbers, "reviewed"
        lines = [header] if header else []
        lines += self._links_lines(job, numbers)
        lines.append("")
        lines.append(
            f'Say "add to cart" to save {"it" if len(numbers) == 1 else "them"}, '
            f'or "show me at the {self.convo.occasion or "event"}".'
        )
        await self.say("\n".join(lines))

    async def _on_links(self, intent: Intent, got_photo: bool) -> None:
        job = self._job()
        if job is None:
            await self.say(self._next_step_hint())
            return
        numbers = self._valid_numbers(intent, job) or self.convo.picked
        numbers = numbers or list(range(1, len(job.looks) + 1))
        await self.say("\n".join(self._links_lines(job, numbers)))

    async def _on_add_to_cart(self, intent: Intent, got_photo: bool) -> None:
        job = self._job()
        if job is None:
            await self.say("There's nothing to add yet. Tell me the occasion first!")
            return
        numbers = self._valid_numbers(intent, job) or self.convo.picked
        if not numbers:
            await self.say(
                f'Which look should I add? (e.g. "add 2 to cart", looks 1–{len(job.looks)})'
            )
            return
        for n in numbers:
            save_look(self.state, self.record, job.looks[n - 1])
        self.convo.picked = numbers
        await self.say(f"Added {_list_numbers(numbers)} to your cart 🛍️\n{self._cart_summary()}")
        await self._send_cart_link()

    async def _on_scene(self, intent: Intent, got_photo: bool) -> None:
        """ "Show me at the party": a photo of you in the look, at the event."""
        job = self._job()
        if job is None:
            await self.say(self._next_step_hint())
            return
        if not scene_slots(self.state):
            await self.say(
                'Event photos are coming soon ✨ For now, pick a favourite or "add to cart".'
            )
            return
        if not self.record.photo_key:
            await self.say("Send me a full-body photo first, and I'll put you there 📸")
            return
        tried = [n for n, look in enumerate(job.looks, 1) if look.tryon.status == "ready"]
        numbers = self._valid_numbers(intent, job) or self.convo.picked
        numbers = numbers or (tried if len(tried) == 1 else [])
        if not numbers:
            await self.say(
                f"Which look should I show at the {self.convo.occasion or 'event'}? "
                '(e.g. "show me 2 at the party")'
            )
            return
        numbers = numbers[:2]  # event photos are the priciest step: at most two per request
        place = self.convo.occasion or "the event"
        scene = ", ".join(filter(None, [f"at a {place}", self.convo.style, "natural lighting"]))
        plural = "s" if len(numbers) > 1 else ""
        await self.say(f"Creating your {place} photo{plural}… about 30 seconds ✨")
        await self.channel.start_typing(self.chat_id)
        self.state.spawn(self._run_scenes(job, numbers, scene, place))

    async def _run_scenes(self, job: Job, numbers: list[int], scene: str, place: str) -> None:
        for n in numbers:
            look = job.looks[n - 1]
            url = await scene_look(self.state, self.record, look, scene)
            if url is None:
                await self.say(f"I couldn't create the {place} photo for look {n}. Try again soon.")
                continue
            try:
                await self.channel.send_image(self.chat_id, url, f"Look {n} at your {place} ✨")
            except ProviderError:
                await self.say(f"I made your {place} photo but couldn't send it. Try again soon.")

    async def _on_unknown(self, intent: Intent, got_photo: bool) -> None:
        if got_photo:
            await self._after_photo()
        else:
            await self.say(self._next_step_hint())

    async def _send_cart_link(self) -> None:
        """A personal link that opens the website as this user (same cart, photo and looks).

        It signs the browser in as them, so it's never posted in a group: it goes to their
        private chat with Stylist instead.
        """
        token = self.state.store.create_link_token(self.record.user.id)
        url = f"{self.state.settings.public_web_url}/?link={token}"
        message = f"See your cart on the web: {url}\n(Personal link, don't share it.)"
        if not self.convo.is_group:
            await self.say(message)
        elif self.record.linq_chat_id:
            await self.channel.send_text(self.record.linq_chat_id, message)
            await self.say("I've sent your cart link to you privately 🔒")
        else:
            await self.say('Text me "cart" privately and I\'ll send you a link to your cart 🔒')

    # --- helpers ------------------------------------------------------------------------

    def _job(self) -> Job | None:
        return self.state.store.job_by_id(self.convo.job_id or "")

    def _valid_numbers(self, intent: Intent, job: Job) -> list[int]:
        if intent.all:
            return list(range(1, len(job.looks) + 1))
        return [n for n in intent.numbers if 1 <= n <= len(job.looks)]

    def _links_lines(self, job: Job, numbers: list[int]) -> list[str]:
        lines = []
        for n in numbers:
            look = job.looks[n - 1]
            lines.append(f"Look {n}: {look.title}, {money(look.total)} total")
            lines += [
                f"   • {i.name} ({i.store}) {money(i.price)}: {i.buy_url}" for i in look.items
            ]
        return lines

    def _cart_summary(self) -> str:
        items = self.state.store.cart_items(self.record.user.id)
        if not items:
            return "Your cart is empty."
        total = sum(i.product.price.amount_cents for i in items)
        return (
            f"Your cart: {len(items)} item{'s' if len(items) != 1 else ''}, {money(total)} total."
        )

    def _next_step_hint(self) -> str:
        phase = self.convo.phase
        if phase in ("start", "need_details"):
            return GROUP_WELCOME if self.convo.is_group else WELCOME
        if phase == "proposed":
            if self.record.photo_key:
                return 'Which looks should I try on you? Reply "all" or e.g. "1 and 3".'
            return 'Send a full-body photo and tell me which looks to try ("all" or "1 and 3").'
        if phase == "trying":
            return "Still working on your try-ons! 📸"
        return (
            'Reply with a look\'s number for buy links, "add 2 to cart", '
            f'"show me at the {self.convo.occasion or "event"}", or "start over".'
        )

    async def download(self, part: dict) -> bytes | None:
        try:
            return await self.channel.download(part.get("url", ""), MAX_PHOTO_BYTES + 1)
        except ProviderError:
            await self.say("I couldn't download that photo. Could you send it again?")
            return None

    async def _save_photo(self, part: dict) -> bool:
        raw = await self.download(part)
        if raw is None:
            return False
        try:
            await store_photo(self.state, self.record, raw)
            return True
        except PhotoError as e:
            await self.say(e.message)
        return False


def _list_numbers(numbers: list[int]) -> str:
    words = [str(n) for n in numbers]
    joined = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
    return f"look{'s' if len(numbers) > 1 else ''} {joined}"


async def announce_winner(state, chat_id: str) -> None:
    """Group: tally hearts on the latest ballots; the winner becomes the requester's pick."""
    say = lambda text: state.messaging.send_text(chat_id, text)  # noqa: E731
    job = state.store.job_by_id(state.store.group_jobs.get(chat_id, ""))
    if job is None or not job.looks:
        await say("There's nothing to vote on yet. Ask me for looks first!")
        return
    counts = state.store.tally(job.id)
    if not counts:
        await say("No votes yet: ❤️ your favourite look!")
        return
    top = max(counts.values())
    numbers = [n for n, look in enumerate(job.looks, 1) if counts.get(look.id) == top]
    votes = f"{top} vote{'s' if top != 1 else ''}"
    if len(numbers) > 1:
        tied = " and ".join(f"Look {n}" for n in numbers)
        await say(f"It's a tie! {tied} have {votes} each. One more ❤️?")
        return
    convo = state.store.conversation_for_job(job.id)
    record = state.store.users.get(convo.user_id) if convo else None
    if convo is None or record is None:
        await say(f"🏆 Look {numbers[0]} wins with {votes}!")
        return
    look = job.looks[numbers[0] - 1]
    await Flow(state, convo, record).pick(
        numbers, header=f"🏆 Look {numbers[0]} wins with {votes}: {look.title}"
    )
