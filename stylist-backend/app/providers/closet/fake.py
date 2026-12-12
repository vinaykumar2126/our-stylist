"""Fake closet provider: no network. Tags come from a queue (tests set it) or a default."""

from app.providers.closet.base import ClosetPiece, ComboPlan, ItemTags
from app.providers.critic.base import CriticScores

DEFAULT_TAGS = ItemTags(
    name="Grey cotton t-shirt", category="top", colors=["grey"], formality="casual", style=[]
)


class FakeCloset:
    name = "fake"

    def __init__(self, **_settings: object):
        self.queue: list[ItemTags | Exception] = []  # next tag() results, in order

    async def tag(self, image_path: str) -> ItemTags:
        if self.queue:
            nxt = self.queue.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return DEFAULT_TAGS

    async def combos(self, pieces: list[ClosetPiece], occasion: str) -> list[ComboPlan]:
        """Every top with the first bottom (+ first shoes), up to 3; fixed friendly scores."""
        tops = [p for p in pieces if p.category == "top"]
        bottoms = [p for p in pieces if p.category == "bottom"]
        shoes = [p for p in pieces if p.category == "shoes"][:1]
        scores = CriticScores(occasion_fit=8, color_harmony=8, cohesion=8, practicality=8, polish=7)
        return [
            ComboPlan(
                item_ids=[top.id, bottoms[0].id, *[s.id for s in shoes]],
                reason=f"{top.name} with {bottoms[0].name} is an easy win.",
                scores=scores,
            )
            for top in tops[:3]
            if bottoms
        ]
