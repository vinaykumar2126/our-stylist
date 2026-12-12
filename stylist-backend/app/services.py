"""Actions shared by every channel, so the website and iMessage behave identically."""

import asyncio
import uuid

from PIL import UnidentifiedImageError

from app.api.schemas import CartItem, Look
from app.images import normalize_image
from app.store import UserRecord

MAX_PHOTO_BYTES = 25 * 1024 * 1024


class PhotoError(Exception):
    def __init__(self, code: str, message: str, status: int):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)


async def ingest_image(state, raw: bytes) -> tuple[bytes, str]:
    """Normalize any incoming photo (rotate, strip metadata, resize). Returns (bytes, ext)."""
    if len(raw) > MAX_PHOTO_BYTES:
        raise PhotoError("photo_too_large", "Photo must be 25 MB or smaller.", 413)
    try:
        data, mime = await asyncio.to_thread(normalize_image, raw, state.image_policy)
    except (UnidentifiedImageError, OSError) as e:
        raise PhotoError(
            "invalid_image", "We couldn't read that image. Please try a JPEG or PNG photo.", 415
        ) from e
    return data, "jpg" if mime == "image/jpeg" else "png"


async def store_photo(state, record: UserRecord, raw: bytes) -> None:
    """Normalize and store the user's full-body photo (replacing the previous one)."""
    data, ext = await ingest_image(state, raw)
    # TODO(photo check): reject non-full-body photos (422 photo_not_usable) with a vision model.
    key = f"photos/{record.user.id}/{uuid.uuid4().hex}.{ext}"
    state.storage.save(key, data)
    if record.photo_key:
        state.storage.delete(record.photo_key)
    record.photo_key = key


def delete_photo(state, record: UserRecord) -> bool:
    """Delete the user's photo. Returns False if there was none."""
    if not record.photo_key:
        return False
    state.storage.delete(record.photo_key)
    record.photo_key = None
    return True


SIZE_FOR_CATEGORY = {
    "top": "top",
    "dress": "top",
    "outerwear": "top",
    "bottom": "bottom",
    "shoes": "shoes",
}


def save_look(state, record: UserRecord, look: Look) -> Look:
    """Mark a look saved and add its items to the cart (idempotent)."""
    look.saved = True
    items = state.store.cart_items(record.user.id)
    for product in look.items:
        if any(i.product.id == product.id and i.look_id == look.id for i in items):
            continue
        size_field = SIZE_FOR_CATEGORY.get(product.category)
        size = getattr(record.user.sizes, size_field) if size_field else None
        items.append(CartItem(id=str(uuid.uuid4()), product=product, size=size, look_id=look.id))
    return look
