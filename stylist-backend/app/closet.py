"""Roast My Closet: the user's own clothes. Shared by iMessage and the website.

  add_item()  save a photo of one piece; recognize it in the background (vision provider)
  label()     the user describes a piece in words (when recognition fails or is wrong)
  mix()       best outfits from the user's OWN pieces for an occasion (no shopping)
  roast()     a playful, kind Critic verdict on an outfit the user is wearing

Nothing here trusts a model blindly: combos may only use the user's real pieces, need a top +
bottom or a dress, and are scored in code. If a provider fails, simple rules take over.
"""

import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.conversation.intents import OCCASIONS, STYLE_WORDS
from app.providers.closet.base import ClosetPiece, ComboPlan, Formality, ItemTags
from app.providers.critic.base import CriticRequest, CriticResult, CriticScores, weighted_score
from app.providers.critic.service import judge
from app.providers.errors import AllProvidersFailed
from app.providers.router import call_with_fallback
from app.services import ingest_image
from app.store import ClosetRecord, UserRecord

log = logging.getLogger("stylist.closet")

# --- recognizing a piece from words (fallback when the vision model can't) ---------------------

_CATEGORY_WORDS: list[tuple[str, str]] = [
    ("dress", r"dress|jumpsuit|romper|gown|saree|sari|lehenga"),
    ("outerwear", r"jacket|coat|blazer|cardigan|parka|overcoat|trench|vest|gilet"),
    ("shoes", r"shoes?|boots?|sneakers?|trainers|heels|loafers|sandals|flats|oxfords|mules"),
    ("bottom", r"jeans|pants|trousers|chinos|shorts|skirt|leggings|joggers|slacks"),
    ("top", r"shirt|t-?shirt|tee|top|blouse|sweater|jumper|hoodie|sweatshirt|polo|kurta|tank"),
    ("accessory", r"bag|belt|hat|cap|scarf|watch|necklace|earrings|tie|bracelet|sunglasses"),
]
_COLORS = [
    "black",
    "white",
    "grey",
    "gray",
    "navy",
    "blue",
    "red",
    "green",
    "olive",
    "yellow",
    "pink",
    "purple",
    "brown",
    "beige",
    "cream",
    "tan",
    "khaki",
    "burgundy",
    "maroon",
    "orange",
    "charcoal",
    "ivory",
    "denim",
    "silver",
    "gold",
]
NEUTRALS = {
    "black",
    "white",
    "grey",
    "gray",
    "navy",
    "beige",
    "cream",
    "tan",
    "khaki",
    "brown",
    "charcoal",
    "ivory",
    "denim",
    "indigo",
}


def tags_from_text(text: str) -> ItemTags | None:
    """'black skinny jeans' -> bottom, black. None if no clothing word is found."""
    t = text.lower()
    category = next((c for c, words in _CATEGORY_WORDS if re.search(rf"\b({words})\b", t)), None)
    if category is None:
        return None
    colors = [c for c in _COLORS if re.search(rf"\b{c}\b", t)] or ["unknown"]
    formal = re.search(r"\b(formal|suit|blazer|tuxedo|gown|heels|oxfords|silk|dress shirt)\b", t)
    smart = re.search(r"\b(chinos|button-?down|loafers|blouse|cardigan|polo|trousers)\b", t)
    formality: Formality = "formal" if formal else "smart casual" if smart else "casual"
    name = re.sub(r"^((it'?s|that'?s|this is)\s+)?((an?|my|the)\s+)?", "", text.strip(), flags=re.I)
    return ItemTags(
        name=name[:60].strip().capitalize() or category,
        category=category,  # type: ignore[arg-type]
        colors=colors[:4],
        formality=formality,
        style=[w for w in STYLE_WORDS if re.search(rf"\b{re.escape(w)}\b", t)][:5],
    )


def item_name(item: ClosetRecord) -> str:
    return item.tags.name if item.tags else "Unnamed piece"


# --- adding pieces --------------------------------------------------------------------------


async def add_item(
    state,
    record: UserRecord,
    raw: bytes,
    on_done: Callable[[ClosetRecord], Awaitable[None]] | None = None,
) -> ClosetRecord:
    """Save one clothing photo now; recognize it in the background, then call on_done."""
    data, ext = await ingest_image(state, raw)  # raises PhotoError for bad files
    item_id = uuid.uuid4().hex[:12]
    key = f"closet/{record.user.id}/{item_id}.{ext}"
    state.storage.save(key, data)
    item = ClosetRecord(id=item_id, user_id=record.user.id, image_key=key)
    state.store.closet(record.user.id).append(item)
    state.spawn(_recognize(state, item, on_done))
    return item


async def _recognize(state, item: ClosetRecord, on_done) -> None:
    path = str(state.storage.local_path(item.image_key))
    try:
        item.tags = await call_with_fallback(
            "closet_tag", state.closet_slots, lambda p: p.tag(path)
        )
        item.status = "ready"
    except AllProvidersFailed:
        item.status = "failed"  # the user can describe it in words (label())
    if on_done:
        try:
            await on_done(item)
        except Exception:
            log.exception("closet on_done failed for item %s", item.id)


def label(item: ClosetRecord, text: str) -> bool:
    """Set a piece's tags from the user's words. False if no clothing word was understood."""
    tags = tags_from_text(text)
    if tags is None:
        return False
    item.tags, item.status = tags, "ready"
    return True


def remove_item(state, record: UserRecord, item: ClosetRecord) -> None:
    state.store.closet(record.user.id).remove(item)
    state.storage.delete(item.image_key)


# --- mix & match ------------------------------------------------------------------------------


@dataclass
class Combo:
    items: list[ClosetRecord]
    reason: str
    score: float | None = None  # None when the rules (not a stylist model) picked it
    scores: CriticScores | None = None


def occasion_formality(occasion: str) -> Formality:
    t = occasion.lower()
    if re.search(r"\b(wedding|gala|funeral|interview|prom|black tie|formal|church|temple)\b", t):
        return "formal"
    if re.search(r"\b(office|work|dinner|date|party|christmas|meeting|brunch|festival)\b", t):
        return "smart casual"
    return "casual"


def _ready(state, record: UserRecord) -> list[ClosetRecord]:
    return [i for i in state.store.closet(record.user.id) if i.status == "ready" and i.tags]


def can_mix(state, record: UserRecord) -> bool:
    cats = {i.tags.category for i in _ready(state, record)}
    return "dress" in cats or {"top", "bottom"} <= cats


def validate_combo(plan: ComboPlan, by_id: dict[str, ClosetRecord]) -> list[ClosetRecord] | None:
    """The user's real pieces, a complete outfit, one piece per category. Else None."""
    if len(set(plan.item_ids)) != len(plan.item_ids) or any(i not in by_id for i in plan.item_ids):
        return None  # an invented or repeated piece
    items = [by_id[i] for i in plan.item_ids]
    cats = [i.tags.category for i in items]
    if len(set(cats)) != len(cats):
        return None  # e.g. two tops
    if "dress" in cats and ("top" in cats or "bottom" in cats):
        return None
    if "dress" not in cats and not {"top", "bottom"} <= set(cats):
        return None  # incomplete outfit
    return items


async def mix(state, record: UserRecord, occasion: str) -> list[Combo]:
    """Up to 3 outfits from the user's own closet for `occasion` (stylist model, else rules)."""
    ready = _ready(state, record)
    by_id = {i.id: i for i in ready}
    pieces = [ClosetPiece(id=i.id, **i.tags.model_dump()) for i in ready]
    try:
        plans = await call_with_fallback(
            "closet_mix", state.closet_slots, lambda p: p.combos(pieces, occasion)
        )
    except AllProvidersFailed:
        plans = []
    combos: list[Combo] = []
    for plan in plans:
        items = validate_combo(plan, by_id)
        if items and not any({i.id for i in items} == {i.id for i in c.items} for c in combos):
            combos.append(Combo(items, plan.reason, weighted_score(plan.scores), plan.scores))
    return combos[:3] or rule_combos(ready, occasion)


def rule_combos(items: list[ClosetRecord], occasion: str) -> list[Combo]:
    """No model needed: match formality to the occasion and pair colors that go together."""
    want = occasion_formality(occasion)
    levels = {"casual": 0, "smart casual": 1, "formal": 2}

    def fit(i: ClosetRecord) -> int:
        return -abs(levels[i.tags.formality] - levels[want])

    def pair(a: ClosetRecord, b: ClosetRecord) -> int:
        ca, cb = set(a.tags.colors), set(b.tags.colors)
        if ca <= NEUTRALS or cb <= NEUTRALS:
            return 2  # neutrals go with anything
        return 1 if ca & cb else 0

    by_cat: dict[str, list[ClosetRecord]] = {}
    for i in items:
        by_cat.setdefault(i.tags.category, []).append(i)
    shoes = sorted(by_cat.get("shoes", []), key=fit, reverse=True)
    bases = [[d] for d in by_cat.get("dress", [])] + [
        [t, b] for t in by_cat.get("top", []) for b in by_cat.get("bottom", [])
    ]

    def rank(base: list[ClosetRecord]) -> int:
        return sum(fit(i) for i in base) * 2 + (pair(*base) if len(base) == 2 else 2)

    combos, used_tops = [], set()
    for base in sorted(bases, key=rank, reverse=True):
        if base[0].id in used_tops and len(bases) > 3:
            continue  # variety: a different top per outfit when possible
        used_tops.add(base[0].id)
        outfit = base + shoes[:1]
        names = " + ".join(item_name(i) for i in outfit)
        combos.append(Combo(outfit, f"{names}: a {want} combo that keeps the colors easy."))
        if len(combos) == 3:
            break
    return combos


# --- roast ------------------------------------------------------------------------------------


async def roast(state, image_path: str, occasion: str | None) -> CriticResult:
    """A playful, kind verdict on an outfit the user is wearing. Raises AllProvidersFailed."""
    request = CriticRequest(
        tryon_image=image_path,
        occasion=occasion or "everyday life",
        items=["the outfit in the photo"],
        tone="roast",
    )
    return await judge(state.critic_slots, request)


def find_occasion(text: str) -> str | None:
    """'mix and match for a dinner date' -> 'a dinner date'; falls back to a known occasion."""
    if match := re.search(r"\bfor (?:my |our |the )?(.+)$", text.strip(" .!?"), re.I):
        return match.group(1).strip()
    t = text.lower()
    return next((o for o in OCCASIONS if re.search(rf"\b{re.escape(o)}\b", t)), None)
