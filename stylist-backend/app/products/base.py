"""Product source contract (brief 5.2): local catalog now, Shopify Global Catalog later."""

from typing import Protocol

from pydantic import BaseModel

from app.api.schemas import Category, Product


class CatalogProduct(Product):
    """A product plus internal fields never sent to clients."""

    occasion_tags: list[str] = []
    tryon_image: str | None = None  # local garment-only image for try-on (path or storage key)

    def public(self) -> Product:
        return Product.model_validate(self.model_dump(exclude={"occasion_tags", "tryon_image"}))


class ProductQuery(BaseModel):
    text: str = ""  # free-text request, e.g. "cozy christmas party"
    max_price_cents: int | None = None  # per item
    categories: list[Category] | None = None
    limit: int = 50


class ProductSource(Protocol):
    name: str

    def search(self, query: ProductQuery) -> list[CatalogProduct]: ...
    def get(self, product_id: str) -> CatalogProduct | None: ...
