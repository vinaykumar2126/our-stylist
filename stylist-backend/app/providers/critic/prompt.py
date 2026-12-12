"""The Critic's prompt, output schema and safety guard.

Same prompt for every provider (brief 5.3), so scores are comparable across models.
"""

import re

from app.providers.critic.base import CriticJudgment, CriticRequest

SYSTEM_PROMPT = """\
You are Stylist's Critic: an honest, kind fashion stylist judging ONE outfit for ONE occasion.

Score each criterion from 1 to 10 (integers):
- occasion_fit: right for the occasion, dress code, setting and season?
- color_harmony: do the colors work together?
- cohesion: do the pieces belong in one outfit (style, formality, era)?
- practicality: weather, comfort, moving around for this occasion?
- polish: fit of the garments, proportions of the pieces, finishing details?

Score anchors (use the whole range):
9-10 wear it as is | 7-8 strong, one tweak | 5-6 misses something
3-4 wrong for the occasion | 1-2 clashes
Example: a tuxedo at a beach party gets occasion_fit 1-2.

Write:
- reason: ONE specific, friendly sentence about the outfit (max 30 words).
- one_fix: ONE concrete swap, e.g. "Swap the sneakers for brown chelsea boots" (max 20 words).

Strict rules:
- Talk ONLY about the clothes, shoes and accessories.
- NEVER comment on the person's body, shape, weight, height, skin, face, hair, age or
  attractiveness, not even as a compliment.
- Judge the outfit as shown; don't invent items you can't see.

Fidelity checks (only when an ORIGINAL photo is provided, otherwise answer false):
- person_changed: true if the try-on looks like a different person than the original
  (face, hairstyle, skin tone or identity changed).
- proportions_changed: true if the try-on visibly distorts proportions compared with the
  original (e.g. head-to-body size, shoulder width, height). Ignore normal clothing fit changes.

Reply with JSON only, matching the given schema."""


ROAST_ADDENDUM = """

ROAST MODE: this is the person's OWN outfit (not a try-on), shared for a playful roast.
- Make `reason` a witty, affectionate roast of the CLOTHES ONLY: teasing, never mean, never
  about the person. Think a funny friend with great taste, not an insult comic.
- Keep the scores honest; `one_fix` is a genuinely useful swap."""


def system_prompt(tone: str = "standard") -> str:
    return SYSTEM_PROMPT + (ROAST_ADDENDUM if tone == "roast" else "")


def user_text(req: CriticRequest) -> str:
    items = "\n".join(f"- {item}" for item in req.items)
    if req.tone == "roast":
        return (
            f"Occasion: {req.occasion}\n\nThe image shows the person wearing their own outfit. "
            "Roast the clothes (kindly). No original photo, so both fidelity checks are false."
        )
    images = (
        "Image 1 is the ORIGINAL photo of the person. Image 2 is the TRY-ON showing the outfit."
        if req.original_photo
        else "The image is the TRY-ON showing the outfit. No original photo, "
        "so both fidelity checks are false."
    )
    return f"Occasion: {req.occasion}\n\nOutfit items:\n{items}\n\n{images}"


# Sent to providers as a strict JSON schema. Kept free of min/max constraints, which some
# providers' strict mode doesn't support; CriticJudgment (Pydantic) enforces them after.
_INT = {"type": "integer"}
JUDGMENT_JSON_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["scores", "reason", "one_fix", "person_changed", "proportions_changed"],
    "properties": {
        "scores": {
            "type": "object",
            "additionalProperties": False,
            "required": ["occasion_fit", "color_harmony", "cohesion", "practicality", "polish"],
            "properties": {
                "occasion_fit": _INT,
                "color_harmony": _INT,
                "cohesion": _INT,
                "practicality": _INT,
                "polish": _INT,
            },
        },
        "reason": {"type": "string"},
        "one_fix": {"type": "string"},
        "person_changed": {"type": "boolean"},
        "proportions_changed": {"type": "boolean"},
    },
}

# Second line of defense after the prompt: words that signal a comment about the person.
# Word boundaries keep clothing terms like "bodycon", "slim-fit" and "skinny jeans" allowed.
_PERSON_WORDS = re.compile(
    r"\b(body|bodies|weight|overweight|fat|chubby|belly|tummy|physique|figure|curvy|"
    r"skin|complexion|age|aged|older|younger|attractive|handsome|beautiful|ugly|"
    r"face|facial|height)\b",  # not "short"/"tall": "short sleeves", "tall boots" are clothes
    re.IGNORECASE,
)


def mentions_person_text(*texts: str) -> str | None:
    """Return the offending word if any text talks about the person, else None."""
    for text in texts:
        if match := _PERSON_WORDS.search(text):
            return match.group(0)
    return None


def mentions_person(judgment: CriticJudgment) -> str | None:
    """Return the offending word if the critique talks about the person, else None."""
    return mentions_person_text(judgment.reason, judgment.one_fix)
