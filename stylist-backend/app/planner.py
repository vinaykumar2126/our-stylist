"""Outfit planning: turn a request into outfits made ONLY of real catalog products.

Interface + a rule-based planner (works without any API key). The AI Stylist (OpenAI Agents
SDK, brief 3) becomes another StylistPlanner later. Whatever the planner, `validate_plans`
checks every product id and budget in code, so a planner can never invent items or prices.
"""

import itertools
import re
from typing import Protocol

from pydantic import BaseModel

from app.products.base import CatalogProduct, ProductQuery, ProductSource

_BUDGET = re.compile(
    r"\$\s?(\d{2,5})"  # $100
    r"|(\d{2,5})\s*(?:dollars|usd|bucks)\b"  # 100 dollars
    r"|\b(?:under|below|less than|max|budget(?: of| is)?)\s+(\d{2,5})\b",  # under 100
    re.I,
)


class OutfitPlan(BaseModel):
    title: str
    product_ids: list[str]


def parse_budget_cents(text: str) -> int | None:
    """'cozy party under $100' -> 10000. None if no budget is mentioned."""
    match = _BUDGET.search(text)
    if not match:
        return None
    return int(match.group(1) or match.group(2) or match.group(3)) * 100


class StylistPlanner(Protocol):
    name: str

    async def plan(self, request: str, products: ProductSource) -> list[OutfitPlan]: ...


class RuleBasedPlanner:
    """Picks the most relevant top + bottom (+ shoes if the budget allows), up to 3 looks."""

    name = "rules"

    def __init__(self, max_looks: int = 3):
        self.max_looks = max_looks

    async def plan(self, request: str, products: ProductSource) -> list[OutfitPlan]:
        return self.plan_sync(request, products, parse_budget_cents(request))

    def plan_sync(
        self, request: str, products: ProductSource, budget: int | None
    ) -> list[OutfitPlan]:

        def pick(categories: list) -> list[CatalogProduct]:
            q = ProductQuery(text=request, max_price_cents=budget, categories=categories, limit=6)
            return products.search(q)

        tops = pick(["top", "outerwear"])
        bottoms = pick(["bottom"])
        shoes = pick(["shoes"])

        plans: list[OutfitPlan] = []
        used_tops: set[str] = set()
        for top, bottom in itertools.product(tops, bottoms):
            if len(plans) == self.max_looks:
                break
            if top.id in used_tops:  # variety: each look gets a different top
                continue
            items = [top, bottom]
            for shoe in shoes:  # add the best shoe that still fits the budget
                if budget is None or _total(items + [shoe]) <= budget:
                    items.append(shoe)
                    break
            if budget is not None and _total(items) > budget:
                continue
            used_tops.add(top.id)
            plans.append(
                OutfitPlan(title=f"{top.name} + {bottom.name}", product_ids=[p.id for p in items])
            )
        return plans


def _total(items: list[CatalogProduct]) -> int:
    return sum(p.price.amount_cents for p in items)


def validate_plans(
    plans: list[OutfitPlan], products: ProductSource, budget_cents: int | None
) -> list[tuple[OutfitPlan, list[CatalogProduct]]]:
    """Keep only plans whose products all exist and whose total fits the budget."""
    valid = []
    for plan in plans:
        items = [products.get(pid) for pid in plan.product_ids]
        if not items or any(p is None for p in items):
            continue  # unknown product id: the planner made something up
        if budget_cents is not None and _total(items) > budget_cents:
            continue
        valid.append((plan, items))
    return valid
