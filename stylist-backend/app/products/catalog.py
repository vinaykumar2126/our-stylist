"""Local JSON catalog (brief 5.4): real, fixed products, so nothing is ever invented."""

import json
import re
from pathlib import Path

from app.products.base import CatalogProduct, ProductQuery

_WORD = re.compile(r"[a-z]+")


class JsonCatalog:
    name = "catalog"

    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text())
        self.products = [CatalogProduct.model_validate(p) for p in data["products"]]
        self._by_id = {p.id: p for p in self.products}

    def get(self, product_id: str) -> CatalogProduct | None:
        return self._by_id.get(product_id)

    def search(self, query: ProductQuery) -> list[CatalogProduct]:
        words = set(_WORD.findall(query.text.lower()))

        def relevance(p: CatalogProduct) -> int:
            haystack = " ".join([p.name, *p.colors, *p.occasion_tags]).lower()
            return sum(1 for w in words if len(w) > 2 and w in haystack)

        matches = [
            p
            for p in self.products
            if (query.max_price_cents is None or p.price.amount_cents <= query.max_price_cents)
            and (query.categories is None or p.category in query.categories)
        ]
        matches.sort(key=lambda p: (-relevance(p), p.price.amount_cents))
        return matches[: query.limit]
