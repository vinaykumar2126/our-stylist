"""Closet adapter for any OpenAI-compatible API (registered as "nebius" and "openai").

Same plumbing and docs as the Critic (app/providers/llm/openai_json.py). Tagging sends one
clothing photo; combos send only the text tags (faster and cheaper than every photo).
Privacy: closet photos show clothes, not people; they go to the configured provider.
"""

import asyncio
import json

from app.providers.closet.base import ClosetPiece, ComboPlan, ComboPlans, ItemTags
from app.providers.critic.prompt import mentions_person_text
from app.providers.errors import ProviderError, ProviderRejected
from app.providers.llm.openai_json import OpenAICompatibleJSON

CATEGORIES = ["top", "bottom", "dress", "outerwear", "shoes", "accessory"]

TAG_PROMPT = """\
You catalog a person's wardrobe. The photo shows ONE piece of clothing (or a pair of shoes).
Describe it:
- name: short and specific, like a shop would ("White button-down shirt", "Black slim jeans").
- category: top, bottom, dress, outerwear, shoes or accessory (a jumpsuit counts as a dress).
- colors: 1-4 main colors, simple words ("navy", "cream").
- formality: casual, smart casual or formal.
- style: up to 5 words ("cozy", "minimal", "festive"...).
If several items are visible, describe the most prominent one. Reply with JSON only."""

COMBO_PROMPT = """\
You are a stylist working ONLY with the person's own wardrobe (listed below by id).
Build up to 3 outfits for the occasion from these pieces:
- Each outfit: one top + one bottom, OR one dress; optionally outerwear, shoes, one accessory.
- Never repeat the same top across outfits if you have alternatives; never invent pieces.
- Use the occasion's formality; prefer colors that work together.
- reason: ONE friendly sentence about why it works (clothes only, never the person).
- scores: integers 1-10 for occasion_fit, color_harmony, cohesion, practicality, polish.
Reply with JSON only."""

_STR = {"type": "string"}
TAG_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "category", "colors", "formality", "style"],
    "properties": {
        "name": _STR,
        "category": {"type": "string", "enum": CATEGORIES},
        "colors": {"type": "array", "items": _STR},
        "formality": {"type": "string", "enum": ["casual", "smart casual", "formal"]},
        "style": {"type": "array", "items": _STR},
    },
}
_INT = {"type": "integer"}
COMBO_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["combos"],
    "properties": {
        "combos": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["item_ids", "reason", "scores"],
                "properties": {
                    "item_ids": {"type": "array", "items": _STR},
                    "reason": _STR,
                    "scores": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": [
                            "occasion_fit",
                            "color_harmony",
                            "cohesion",
                            "practicality",
                            "polish",
                        ],
                        "properties": {
                            "occasion_fit": _INT,
                            "color_harmony": _INT,
                            "cohesion": _INT,
                            "practicality": _INT,
                            "polish": _INT,
                        },
                    },
                },
            },
        }
    },
}


class OpenAICompatibleCloset(OpenAICompatibleJSON):
    def build_tag_request(self, image_path: str) -> dict:
        if not self.model:
            raise ProviderError(self.name, "no model configured (set it in config.yaml)")
        content = [{"type": "text", "text": "Describe this piece."}, self.image_part(image_path)]
        return self.request(TAG_PROMPT, content, "clothing_item", TAG_SCHEMA)

    def build_combo_request(self, pieces: list[ClosetPiece], occasion: str) -> dict:
        wardrobe = json.dumps([p.model_dump() for p in pieces], ensure_ascii=False)
        text = f"Occasion: {occasion}\n\nWardrobe (JSON):\n{wardrobe}"
        return self.request(COMBO_PROMPT, [{"type": "text", "text": text}], "outfits", COMBO_SCHEMA)

    async def tag(self, image_path: str) -> ItemTags:
        kwargs = await asyncio.to_thread(self.build_tag_request, image_path)
        tags, _ = await self.complete(kwargs, ItemTags)
        return tags

    async def combos(self, pieces: list[ClosetPiece], occasion: str) -> list[ComboPlan]:
        kwargs = self.build_combo_request(pieces, occasion)
        plans, _ = await self.complete(kwargs, ComboPlans)
        for plan in plans.combos:
            if word := mentions_person_text(plan.reason):
                raise ProviderRejected(self.name, f"combo reason mentioned the person ({word!r})")
        return plans.combos
