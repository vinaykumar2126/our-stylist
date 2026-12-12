"""Understanding a message: rule-based (instant, free, no API key).

`understand(text, phase)` returns an Intent. The phase matters: "2" means "try look 2" while
outfit ideas are on the table, and "my favourite is 2" once try-ons are back.
An AI model can replace this later behind the same MessageUnderstanding interface.
"""

import re
from dataclasses import dataclass, field
from typing import Protocol

from app.planner import parse_budget_cents

GREETINGS = {"hi", "hello", "hey", "hiya", "start", "hola", "yo", "sup", "hi there", "hey there"}

OCCASIONS = [
    "christmas party",
    "holiday party",
    "office party",
    "ugly sweater party",
    "new year",
    "nye",
    "christmas",
    "holiday",
    "wedding",
    "engagement",
    "party",
    "birthday",
    "office",
    "work",
    "interview",
    "meeting",
    "conference",
    "date",
    "dinner",
    "brunch",
    "lunch",
    "concert",
    "festival",
    "temple",
    "church",
    "graduation",
    "funeral",
    "beach",
    "vacation",
    "trip",
    "gala",
    "prom",
    "anniversary",
    "baby shower",
    "game",
    "club",
    "bar",
    "hangout",
    "picnic",
]  # longest first wins (multi-word entries listed before their parts)

STYLE_WORDS = [
    "smart casual",
    "business casual",
    "cozy",
    "comfy",
    "warm",
    "casual",
    "formal",
    "elegant",
    "classy",
    "chic",
    "minimal",
    "minimalist",
    "bold",
    "colorful",
    "festive",
    "sporty",
    "streetwear",
    "vintage",
    "relaxed",
    "sharp",
    "dressy",
    "black",
    "white",
    "red",
    "green",
    "blue",
    "navy",
    "neutral",
    "earthy",
    "ugly sweater",
]

_NUMBER_WORDS = {
    "one": 1,
    "first": 1,
    "two": 2,
    "second": 2,
    "three": 3,
    "third": 3,
    "four": 4,
    "fourth": 4,
    "five": 5,
    "fifth": 5,
}
_ALL = re.compile(r"\b(all|everything|every one|all of them|each|both)\b", re.I)
_NUMBERS = re.compile(r"\b(?:#)?([1-9])\b|\b(" + "|".join(_NUMBER_WORDS) + r")\b", re.I)

# Roast My Closet (checked before the cart rules: "add to closet" is not "add to cart").
_ADD_CLOSET = re.compile(r"\b(add|put|save|upload)\b.*\b(closet|wardrobe)\b|^closet mode\b")
_CLOSET_DONE = re.compile(r"^(done|all done|i'?m done|that'?s (all|it)|finished|no more)\b")
_SHOW_CLOSET = re.compile(
    r"\b(my|show( me)?( my)?|what'?s in my|see my) (closet|wardrobe)\b|^(closet|wardrobe)$"
)
_REMOVE_CLOSET = re.compile(r"\b(remove|delete|take out)\b.*\b(closet|wardrobe|item|piece)\b")
_MIX = re.compile(
    r"\bmix\s*(and|&|n|'n')?\s*match\b|\bfrom (my|our) (closet|wardrobe|own clothes|clothes)\b"
    r"|\bstyle (my )?(closet|wardrobe)\b|\bwith what i (have|own)\b|\bclothes i (have|own)\b"
)
_ROAST = re.compile(
    r"\broast\b|\brate (my|this) (outfit|look|fit)\b|\bjudge (my|this) (outfit|fit)\b"
    r"|\bhow do i look\b|\bhow'?s (my|this) (outfit|fit)\b"
)
ITEM_IS = re.compile(r"^(?:item|piece|#)\s*([1-9]\d?)\s*(?:is|=)\s*(?:an?\s+)?(.+)$", re.I)

_START_OVER = re.compile(r"^(start over|restart|reset|start again|new (look|occasion|request))\b")
_DELETE_PHOTO = re.compile(r"\bdelete\s+(my\s+)?photo\b")
_HELP = re.compile(r"^(help|what can you do|how does (this|it) work)\b")
_ADD_TO_CART = re.compile(r"\b(add|put)\b.*\b(cart|bag|basket)\b|^(add|save)\b|\bsave\b")
_CART = re.compile(r"\b(my )?(cart|basket|bag)\b")
_SCENE = re.compile(
    r"\bshow (me|us)\b.*\b(at|in)\b|\bat the (event|party|venue|wedding|dinner)\b"
    r"|\b(event|scene) (photo|pic|picture)s?\b|\bshow (me|us) there\b"
)
_LINKS = re.compile(r"\b(links?|where (can|do) (i|we) buy|how (do|can) (i|we) buy|buy it|shop)\b")
_TRY = re.compile(r"\b(try|try on|see|show)\b")
_SKIP = re.compile(r"^(skip|no|nope|none|nothing|any|anything|whatever|go|just go|no budget|nah)\b")
# Words that carry no styling information ("give me some looks please").
_FILLER = {
    "give",
    "me",
    "my",
    "some",
    "a",
    "an",
    "the",
    "look",
    "looks",
    "outfit",
    "outfits",
    "please",
    "pls",
    "want",
    "need",
    "i",
    "show",
    "get",
    "new",
    "can",
    "you",
    "for",
    "us",
    "clothes",
    "ideas",
    "idea",
    "something",
    "stylist",
    "stylish",
    "help",
    "with",
}
_RESULTS = re.compile(r"\b(results?|winner|who won|tally|votes?|count)\b")


@dataclass
class Intent:
    kind: str  # see understand() for the list
    numbers: list[int] = field(default_factory=list)
    all: bool = False
    occasion: str | None = None
    budget_cents: int | None = None
    style: str | None = None
    text: str = ""


class MessageUnderstanding(Protocol):
    def understand(self, text: str, phase: str) -> Intent: ...


def parse_numbers(text: str) -> tuple[list[int], bool]:
    """'1 and 3' -> ([1, 3], False); 'all of them' -> ([], True)."""
    numbers: list[int] = []
    for digit, word in _NUMBERS.findall(text):
        n = int(digit) if digit else _NUMBER_WORDS[word.lower()]
        if n not in numbers:
            numbers.append(n)
    return numbers, bool(_ALL.search(text))


def _find_occasion(text: str) -> str | None:
    for occasion in OCCASIONS:
        if re.search(rf"\b{re.escape(occasion)}\b", text):
            return occasion
    return None


def _find_style(text: str) -> str | None:
    found = [w for w in STYLE_WORDS if re.search(rf"\b{re.escape(w)}\b", text)]
    return ", ".join(found) or None


def understand(text: str, phase: str) -> Intent:
    """Kinds: greet, help, start_over, delete_photo, roast, mix, add_to_closet,
    remove_from_closet, show_closet, label, closet_done, cart, add_to_cart, scene, links,
    results, try, pick, skip, occasion, details, unknown."""
    raw = text.strip()
    t = raw.lower().strip(" !.?")
    numbers, every = parse_numbers(t)
    base = {"numbers": numbers, "all": every, "text": raw}

    if not t:
        return Intent("greet", **base)  # e.g. just "Stylist" in a group: someone saying hello
    if t in GREETINGS:
        return Intent("greet", **base)
    if _HELP.search(t):
        return Intent("help", **base)
    if _START_OVER.search(t):
        return Intent("start_over", **base)
    if _DELETE_PHOTO.search(t):
        return Intent("delete_photo", **base)
    if _ROAST.search(t):
        return Intent("roast", **base, occasion=_find_occasion(t))
    # Commands that mention the closet come before "mix" ("remove 2 from my closet").
    if _REMOVE_CLOSET.search(t):
        return Intent("remove_from_closet", **base)
    if _ADD_CLOSET.search(t):
        return Intent("add_to_closet", **base)
    if _MIX.search(t):
        return Intent("mix", **base, occasion=_find_occasion(t))
    if _SHOW_CLOSET.search(t):
        return Intent("show_closet", **base)
    if ITEM_IS.match(t):
        return Intent("label", **base)
    if _CLOSET_DONE.search(t):
        return Intent("closet_done", **base)
    if _SCENE.search(t):
        return Intent("scene", **base)
    if _ADD_TO_CART.search(t):
        return Intent("add_to_cart", **base)
    if _CART.search(t):
        return Intent("cart", **base)
    if _LINKS.search(t):
        return Intent("links", **base)
    if _RESULTS.search(t) and len(t.split()) <= 4:
        return Intent("results", **base)

    occasion = _find_occasion(t)
    budget = parse_budget_cents(t)
    style = _find_style(t)
    details = {"occasion": occasion, "budget_cents": budget, "style": style}

    # Choosing looks: "try 1 and 3", "all", or a bare "2" while ideas are on the table.
    choosing = (numbers or every) and not occasion and budget is None
    if choosing and (_TRY.search(t) or phase == "proposed"):
        return Intent("try", **base)
    if choosing and phase == "reviewed":
        return Intent("pick", **base)
    if phase == "need_details" and _SKIP.search(t):
        return Intent("skip", **base)
    if occasion:
        return Intent("occasion", **base, **details)
    if budget is not None or style:
        return Intent("details", **base, **details)
    if phase in ("start", "need_details") and not set(re.findall(r"[a-z']+", t)) - _FILLER:
        return Intent("greet", **base)  # "give me my looks": no occasion yet, so ask for one
    if phase in ("start", "need_details") and len(t.split()) >= 3:
        # Free-form description ("something for my sister's engagement"): use it as is.
        return Intent("occasion" if phase == "start" else "details", **base, style=raw)
    return Intent("unknown", **base)
