"""HTTP routes implementing docs/API.md v1."""

import uuid

from fastapi import APIRouter, Depends, Response, UploadFile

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
    SessionOut,
    SessionRequest,
    StyleAccepted,
    StyleRequest,
    User,
    UserPatch,
)
from app.jobs import ack_message, run_style_job, start_job
from app.services import MAX_PHOTO_BYTES, PhotoError, delete_photo, save_look, store_photo
from app.store import UserRecord

router = APIRouter()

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


# --- linking: open the website as your iMessage self -------------------------


@router.post("/api/session", response_model=SessionOut)
def create_session(body: SessionRequest, state: AppState = Depends(get_state)) -> SessionOut:
    session = state.store.claim_link(body.link_token)
    if session is None:
        raise ApiError(
            401, "unauthorized", 'This link has expired. Text Stylist "cart" for a new one.'
        )
    return SessionOut(session_token=session)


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
    try:
        await store_photo(state, record, raw)
    except PhotoError as e:
        raise ApiError(e.status, e.code, e.message) from e
    return user_view(state, record)


@router.delete("/api/photo", status_code=204)
def delete_photo_route(
    state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Response:
    delete_photo(state, record)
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
