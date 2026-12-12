"""HTTP routes implementing docs/API.md v1."""

import asyncio
import uuid

from fastapi import APIRouter, Depends, Response, UploadFile
from PIL import UnidentifiedImageError

from app.api.deps import AppState, current_user, get_state
from app.api.errors import ApiError
from app.api.schemas import (
    Cart,
    CartAdd,
    CartGroup,
    CartItem,
    Health,
    Job,
    Look,
    LooksList,
    Money,
    StyleAccepted,
    StyleRequest,
    User,
    UserPatch,
)
from app.images import normalize_image
from app.jobs import ack_message, run_style_job, start_job
from app.store import UserRecord

router = APIRouter()

MAX_PHOTO_BYTES = 25 * 1024 * 1024
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}


def user_view(state: AppState, record: UserRecord) -> User:
    photo_url = state.storage.url(record.photo_key) if record.photo_key else None
    return record.user.model_copy(
        update={"has_photo": bool(record.photo_key), "photo_url": photo_url}
    )


# --- health ---------------------------------------------------------------


@router.get("/health", response_model=Health)
def health(state: AppState = Depends(get_state)) -> Health:
    return Health(
        tryon=[s.provider.name for s in state.tryon_slots],
        critic=[s.provider.name for s in state.critic_slots],
    )


# --- profile and photo ------------------------------------------------------


@router.get("/api/me", response_model=User)
def get_me(
    state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> User:
    return user_view(state, record)


@router.patch("/api/me", response_model=User)
def patch_me(
    patch: UserPatch,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> User:
    if patch.sizes is not None:
        changes = patch.sizes.model_dump(exclude_unset=True)
        record.user.sizes = record.user.sizes.model_copy(update=changes)
    return user_view(state, record)


@router.post("/api/photo", response_model=User)
async def upload_photo(
    photo: UploadFile,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> User:
    if photo.content_type and photo.content_type.lower() not in ALLOWED_PHOTO_TYPES:
        raise ApiError(415, "invalid_image", "Please choose a JPEG, PNG, WebP, or HEIC photo.")
    raw = await photo.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise ApiError(413, "photo_too_large", "Photo must be 25 MB or smaller.")
    try:
        data, mime = await asyncio.to_thread(normalize_image, raw, state.image_policy)
    except (UnidentifiedImageError, OSError) as e:
        raise ApiError(
            415, "invalid_image", "We couldn't read that image. Please try a JPEG or PNG photo."
        ) from e
    # TODO(photo check): reject non-full-body photos with 422 photo_not_usable (vision model).
    ext = "jpg" if mime == "image/jpeg" else "png"
    key = f"photos/{record.user.id}/{uuid.uuid4().hex}.{ext}"
    state.storage.save(key, data)
    if record.photo_key:
        state.storage.delete(record.photo_key)
    record.photo_key = key
    return user_view(state, record)


@router.delete("/api/photo", status_code=204)
def delete_photo(
    state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Response:
    if record.photo_key:
        state.storage.delete(record.photo_key)
        record.photo_key = None
    return Response(status_code=204)


# --- styling ------------------------------------------------------------------


@router.post("/api/style", response_model=StyleAccepted, status_code=202)
async def style(
    body: StyleRequest,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> StyleAccepted:
    if state.store.active_job(record.user.id):
        raise ApiError(409, "job_in_progress", "Still working on your last request!")
    job = start_job(state, record, body.text)
    state.spawn(run_style_job(state, record, job))
    return StyleAccepted(job_id=job.id, message=ack_message(body.text))


@router.get("/api/jobs/{job_id}", response_model=Job)
def get_job(
    job_id: str, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Job:
    job = state.store.get_job(record.user.id, job_id)
    if job is None:
        raise ApiError(404, "not_found", "Styling request not found.")
    return job


# --- looks ----------------------------------------------------------------------


@router.get("/api/looks", response_model=LooksList)
def get_looks(
    saved: bool = False,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> LooksList:
    looks = state.store.looks(record.user.id)
    if saved:
        looks = [look for look in looks if look.saved]
    return LooksList(looks=looks[:50])


SIZE_FOR_CATEGORY = {
    "top": "top",
    "dress": "top",
    "outerwear": "top",
    "bottom": "bottom",
    "shoes": "shoes",
}


def save_look(state: AppState, record: UserRecord, look: Look) -> Look:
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


@router.post("/api/looks/{look_id}/save", response_model=Look)
def save_look_route(
    look_id: str, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Look:
    look = state.store.find_look(record.user.id, look_id)
    if look is None:
        raise ApiError(404, "not_found", "Look not found.")
    return save_look(state, record, look)


# --- cart -------------------------------------------------------------------------


def cart_view(items: list[CartItem]) -> Cart:
    groups: dict[str, list[CartItem]] = {}
    for item in items:
        groups.setdefault(item.product.store, []).append(item)

    def total(xs: list[CartItem]) -> Money:
        return Money(amount_cents=sum(i.product.price.amount_cents for i in xs))

    return Cart(
        groups=[CartGroup(store=s, items=xs, subtotal=total(xs)) for s, xs in groups.items()],
        total=total(items),
    )


@router.get("/api/cart", response_model=Cart)
def get_cart(
    state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Cart:
    return cart_view(state.store.cart_items(record.user.id))


@router.post("/api/cart", response_model=CartItem, status_code=201)
def add_to_cart(
    body: CartAdd, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> CartItem:
    product = state.products.get(body.product_id)
    if product is None:
        raise ApiError(404, "not_found", "Product not found.")
    item = CartItem(
        id=str(uuid.uuid4()), product=product.public(), size=body.size, look_id=body.look_id
    )
    state.store.cart_items(record.user.id).append(item)
    return item


@router.delete("/api/cart/{item_id}", status_code=204)
def remove_from_cart(
    item_id: str, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Response:
    items = state.store.cart_items(record.user.id)
    remaining = [i for i in items if i.id != item_id]
    if len(remaining) == len(items):
        raise ApiError(404, "not_found", "That item is no longer in your cart.")
    items[:] = remaining
    return Response(status_code=204)
