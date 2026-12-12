"""Roast My Closet over HTTP (docs/API.md): the website's view of the same closet as iMessage.

Mix & match and roasts take seconds (vision/LLM calls), so like styling jobs they are started
with a POST (202 + id) and polled with a GET.
"""

import uuid

from fastapi import APIRouter, Depends, Form, Response, UploadFile

from app import closet
from app.api.deps import AppState, current_user, get_state
from app.api.errors import ApiError
from app.api.schemas import (
    ClosetItemOut,
    ClosetItemPatch,
    ClosetList,
    ComboOut,
    CriticScoresOut,
    Mix,
    MixAccepted,
    MixRequest,
    Roast,
    RoastAccepted,
)
from app.providers.closet.base import ItemTags
from app.providers.errors import AllProvidersFailed
from app.services import MAX_PHOTO_BYTES, PhotoError, ingest_image
from app.store import ClosetRecord, UserRecord

router = APIRouter()


def item_view(state: AppState, item: ClosetRecord) -> ClosetItemOut:
    tags = item.tags
    return ClosetItemOut(
        id=item.id,
        name=tags.name if tags else None,
        category=tags.category if tags else None,
        colors=tags.colors if tags else [],
        formality=tags.formality if tags else None,
        image_url=state.storage.url(item.image_key),
        status=item.status,
        added_at=item.added_at,
    )


def _find(state: AppState, record: UserRecord, item_id: str) -> ClosetRecord:
    item = next((i for i in state.store.closet(record.user.id) if i.id == item_id), None)
    if item is None:
        raise ApiError(404, "not_found", "That piece isn't in your closet.")
    return item


async def _read_photo(photo: UploadFile) -> bytes:
    raw = await photo.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise ApiError(413, "photo_too_large", "Photo must be 25 MB or smaller.")
    return raw


# --- closet pieces ------------------------------------------------------------------------------


@router.get("/api/closet", response_model=ClosetList)
def list_closet(
    state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> ClosetList:
    return ClosetList(items=[item_view(state, i) for i in state.store.closet(record.user.id)])


@router.post("/api/closet", response_model=ClosetItemOut, status_code=201)
async def add_to_closet(
    photo: UploadFile,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> ClosetItemOut:
    """One photo = one piece. Recognition runs in the background (status: tagging)."""
    try:
        item = await closet.add_item(state, record, await _read_photo(photo))
    except PhotoError as e:
        raise ApiError(e.status, e.code, e.message) from e
    return item_view(state, item)


@router.patch("/api/closet/{item_id}", response_model=ClosetItemOut)
def fix_closet_item(
    item_id: str,
    patch: ClosetItemPatch,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> ClosetItemOut:
    """Correct a piece. A piece that was never recognized needs a name or a category."""
    item = _find(state, record, item_id)
    changes = patch.model_dump(exclude_unset=True, exclude_none=True)
    base = item.tags or (closet.tags_from_text(patch.name) if patch.name else None)
    if base is None:
        if "category" not in changes:
            raise ApiError(400, "invalid_request", 'Tell us what it is, e.g. "Black jeans".')
        base = ItemTags(
            name=patch.name or changes["category"].capitalize(),
            category=changes["category"],
            colors=["unknown"],
            formality="casual",
        )
    item.tags, item.status = base.model_copy(update=changes), "ready"
    return item_view(state, item)


@router.delete("/api/closet/{item_id}", status_code=204)
def delete_closet_item(
    item_id: str, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Response:
    closet.remove_item(state, record, _find(state, record, item_id))
    return Response(status_code=204)


# --- mix & match --------------------------------------------------------------------------------


@router.post("/api/closet/mix", response_model=MixAccepted, status_code=202)
async def start_mix(
    body: MixRequest,
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> MixAccepted:
    if not closet.can_mix(state, record):
        raise ApiError(
            422,
            "closet_incomplete",
            "Add at least a top and a bottom (or a dress) to your closet first.",
        )
    mix = Mix(id=uuid.uuid4().hex, occasion=body.occasion)
    state.store.mixes[mix.id] = (record.user.id, mix)

    async def run() -> None:
        combos = await closet.mix(state, record, body.occasion)
        mix.combos = [
            ComboOut(
                items=[item_view(state, i) for i in c.items],
                reason=c.reason,
                score=c.score,
                scores=CriticScoresOut(**c.scores.model_dump()) if c.scores else None,
            )
            for c in combos
        ]
        mix.status = "done" if combos else "failed"
        mix.message = None if combos else "We couldn't build a full outfit from your closet."

    state.spawn(run())
    return MixAccepted(mix_id=mix.id)


@router.get("/api/closet/mix/{mix_id}", response_model=Mix)
def get_mix(
    mix_id: str, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Mix:
    owner, mix = state.store.mixes.get(mix_id, (None, None))
    if owner != record.user.id:
        raise ApiError(404, "not_found", "Mix not found.")
    return mix


# --- roast --------------------------------------------------------------------------------------


@router.post("/api/roast", response_model=RoastAccepted, status_code=202)
async def start_roast(
    photo: UploadFile,
    occasion: str | None = Form(default=None, max_length=200),
    state: AppState = Depends(get_state),
    record: UserRecord = Depends(current_user),
) -> RoastAccepted:
    """A playful, kind verdict on an outfit the user is wearing. The photo isn't kept."""
    try:
        data, ext = await ingest_image(state, await _read_photo(photo))
    except PhotoError as e:
        raise ApiError(e.status, e.code, e.message) from e
    key = f"roasts/{record.user.id}/{uuid.uuid4().hex}.{ext}"
    state.storage.save(key, data)
    roast = Roast(id=uuid.uuid4().hex, occasion=occasion)
    state.store.roasts[roast.id] = (record.user.id, roast)

    async def run() -> None:
        try:
            result = await closet.roast(state, str(state.storage.local_path(key)), occasion)
            roast.score, roast.reason, roast.one_fix = result.score, result.reason, result.one_fix
            roast.scores = CriticScoresOut(**result.scores.model_dump())
            roast.status = "done"
        except AllProvidersFailed:
            roast.status, roast.message = "failed", "Our roast oven is cold right now. Try again."
        finally:
            state.storage.delete(key)

    state.spawn(run())
    return RoastAccepted(roast_id=roast.id)


@router.get("/api/roast/{roast_id}", response_model=Roast)
def get_roast(
    roast_id: str, state: AppState = Depends(get_state), record: UserRecord = Depends(current_user)
) -> Roast:
    owner, roast = state.store.roasts.get(roast_id, (None, None))
    if owner != record.user.id:
        raise ApiError(404, "not_found", "Roast not found.")
    return roast
