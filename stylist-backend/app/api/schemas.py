"""API response/request models: a field-for-field mirror of docs/API.md (the contract).

Change these only together with docs/API.md, via a PR both frontend and backend approve.
"""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class Money(BaseModel):
    amount_cents: int
    currency: str = "USD"


class Sizes(BaseModel):
    top: str | None = None
    bottom: str | None = None
    shoes: str | None = None


class User(BaseModel):
    id: str
    email: str | None = None
    sizes: Sizes = Field(default_factory=Sizes)
    has_photo: bool = False
    photo_url: str | None = None
    style_profile: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class SizesPatch(BaseModel):
    top: str | None = None
    bottom: str | None = None
    shoes: str | None = None


class UserPatch(BaseModel):
    sizes: SizesPatch | None = None


Category = Literal["top", "bottom", "dress", "outerwear", "shoes", "accessory"]


class Product(BaseModel):
    id: str
    name: str
    store: str
    category: Category
    colors: list[str]
    price: Money
    sizes: list[str]
    image_url: str
    buy_url: str


class TryOn(BaseModel):
    status: Literal["pending", "ready", "failed", "skipped"] = "pending"
    image_url: str | None = None


class CriticScoresOut(BaseModel):
    occasion_fit: int
    color_harmony: int
    cohesion: int
    practicality: int
    polish: int


class CriticOut(BaseModel):
    status: Literal["pending", "ready", "failed"] = "pending"
    score: float | None = None
    scores: CriticScoresOut | None = None
    reason: str | None = None
    one_fix: str | None = None


class Look(BaseModel):
    id: str
    job_id: str
    title: str
    items: list[Product]
    total: Money
    tryon: TryOn = Field(default_factory=TryOn)
    critic: CriticOut = Field(default_factory=CriticOut)
    saved: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class Job(BaseModel):
    id: str
    status: Literal["working", "done", "failed"] = "working"
    request_text: str
    message: str
    created_at: datetime = Field(default_factory=utcnow)
    looks: list[Look] = Field(default_factory=list)


class StyleRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class StyleAccepted(BaseModel):
    job_id: str
    message: str


class LooksList(BaseModel):
    looks: list[Look]


class CartItem(BaseModel):
    id: str
    product: Product
    size: str | None = None
    look_id: str | None = None
    added_at: datetime = Field(default_factory=utcnow)


class CartGroup(BaseModel):
    store: str
    items: list[CartItem]
    subtotal: Money


class Cart(BaseModel):
    groups: list[CartGroup]
    total: Money


class CartAdd(BaseModel):
    product_id: str
    size: str | None = None
    look_id: str | None = None


class SessionRequest(BaseModel):
    link_token: str = Field(min_length=10, max_length=200)


class SessionOut(BaseModel):
    session_token: str


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    tryon: list[str]
    critic: list[str]
