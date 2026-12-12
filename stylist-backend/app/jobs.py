"""The styling pipeline, as reusable steps shared by every channel (brief 5.1).

  plan_outfits()  -> outfit ideas from real catalog products (no try-on yet)
  finish_looks()  -> try-on + Critic for the chosen looks in parallel, each sent when done
  run_style_job() -> both steps for every look: the website's POST /api/style

iMessage runs the steps separately so the user picks which looks to try (app/conversation/flow.py).
Guards: every external call has a timeout (the provider router), a failing look never fails the
job, and nothing here raises.
"""

import asyncio
import logging
import shutil
import uuid
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.api.schemas import CriticOut, CriticScoresOut, Job, Look, Money
from app.planner import RuleBasedPlanner, parse_budget_cents, validate_plans
from app.products.base import CatalogProduct
from app.providers.critic.base import CriticRequest
from app.providers.critic.service import judge
from app.providers.errors import AllProvidersFailed
from app.providers.tryon.base import TryOnRequest
from app.providers.tryon.service import try_on
from app.settings import BACKEND_ROOT
from app.store import UserRecord

log = logging.getLogger("stylist.jobs")
PLANNER = RuleBasedPlanner()


class JobListener(Protocol):
    """Channel hooks (e.g. iMessage sends texts/photos). The website just polls the job."""

    async def on_outfits(self, job: Job) -> None: ...
    async def on_look_ready(self, job: Job, look: Look) -> None: ...
    async def on_finished(self, job: Job) -> None: ...


def ack_message(text: str) -> str:
    budget = parse_budget_cents(text)
    suffix = f" under ${budget // 100}" if budget else ""
    return f"On it! Finding looks{suffix} for you 🎄"


def start_job(state, record: UserRecord, text: str) -> Job:
    job = Job(id=str(uuid.uuid4()), request_text=text.strip(), message=ack_message(text))
    state.store.add_job(record.user.id, job)
    return job


async def run_style_job(state, record: UserRecord, job: Job, listener: JobListener | None = None):
    try:
        await _run(state, record, job, listener)
    except Exception:  # last-resort guard: a job must never crash the server
        log.exception("style job %s crashed", job.id)
        job.status = "failed"
    if listener:
        try:
            await listener.on_finished(job)
        except Exception:
            log.exception("listener.on_finished failed for job %s", job.id)


async def _run(state, record: UserRecord, job: Job, listener: JobListener | None) -> None:
    looks = plan_outfits(state, job)
    if not looks:
        return
    if listener:
        await _safe(listener.on_outfits(job), "on_outfits")

    async def on_ready(look: Look) -> None:
        if listener:
            await _safe(listener.on_look_ready(job, look), "on_look_ready")

    await finish_looks(state, record, job, looks, on_ready)


def plan_outfits(state, job: Job, budget_cents: int | None = None) -> list[Look]:
    """Fill job.looks with outfit ideas made only of real catalog items (validated in code).

    Try-on starts as "skipped" until finish_looks() runs for a look. No match -> job "failed".
    """
    budget = budget_cents if budget_cents is not None else parse_budget_cents(job.request_text)
    plans = PLANNER.plan_sync(job.request_text, state.products, budget)
    chosen = validate_plans(plans, state.products, budget)
    if not chosen:
        job.status = "failed"
        job.message = (
            "I couldn't find matching items in the catalog. Try a different occasion or budget."
        )
        return []
    job.looks = [
        Look(
            id=str(uuid.uuid4()),
            job_id=job.id,
            title=plan.title,
            items=[p.public() for p in items],
            total=Money(amount_cents=sum(p.price.amount_cents for p in items)),
            tryon={"status": "skipped"},
        )
        for plan, items in chosen
    ]
    return job.looks


async def finish_looks(
    state,
    record: UserRecord,
    job: Job,
    looks: list[Look],
    on_ready: Callable[[Look], Awaitable[None]] | None = None,
) -> None:
    """Try-on + Critic for `looks` in parallel; `on_ready` gets each one as soon as it's done."""
    job.status = "working"
    for look in looks:
        look.tryon.status, look.tryon.image_url = "pending", None
        look.critic = CriticOut(status="pending")
    tasks = [_finish_look(state, record, job, look, _catalog_items(state, look)) for look in looks]
    for done in asyncio.as_completed(tasks):
        look = await done
        if on_ready:
            await _safe(on_ready(look), "on_ready")
    job.status = "done"


def scene_slots(state) -> list:
    """Try-on providers that can put the person in a scene AND are configured (e.g. have a key)."""
    return [
        slot
        for slot in state.tryon_slots
        if "scene" in slot.provider.capabilities and getattr(slot.provider, "available", True)
    ]


async def scene_look(state, record: UserRecord, look: Look, scene: str) -> str | None:
    """A photo of the user wearing `look` at the event. Returns its URL, or None on failure.

    Uses the original photo + the look's garments + the scene in one call (scene-capable
    providers only; Google VTO can't do scenes). Callers check scene_slots() first.
    """
    garments = [p for p in _catalog_items(state, look) if p.tryon_image]
    slots = scene_slots(state)
    if not (record.photo_key and garments and slots):
        return None
    request = TryOnRequest(
        person_image=str(state.storage.local_path(record.photo_key)),
        garments=[str(BACKEND_ROOT / p.tryon_image) for p in garments],
        scene=scene,
    )
    try:
        result = await try_on(slots, request)
    except AllProvidersFailed:
        return None
    key = f"scene/{record.user.id}/{look.id}.png"
    dest = state.storage.local_path(key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.copyfile, result.image, dest)
    return state.storage.url(key)


def _catalog_items(state, look: Look) -> list[CatalogProduct]:
    """The catalog entries behind a look's items (they carry the internal try-on images)."""
    return [p for item in look.items if (p := state.products.get(item.id)) is not None]


async def _finish_look(state, record, job: Job, look: Look, items: list[CatalogProduct]) -> Look:
    """Try-on, then Critic, for one look. Never raises; failures become statuses."""
    try:
        tried_on = [p for p in items if p.tryon_image]
        tryon_path = await _try_on(state, record, look, tried_on)
        if tryon_path is None:
            look.critic = CriticOut(status="failed")  # the Critic judges the try-on photo
            return look
        # The Critic judges only what it can see in the try-on photo.
        await _critique(state, record, job, look, tried_on, tryon_path)
    except Exception:
        log.exception("look %s failed", look.id)
        if look.tryon.status == "pending":
            look.tryon.status = "failed"
        if look.critic.status == "pending":
            look.critic = CriticOut(status="failed")
    return look


async def _try_on(state, record: UserRecord, look: Look, garments: list[CatalogProduct]):
    """Dress the user in the items that have a garment-only photo.

    Items without one are skipped (the dev catalog lacks most photos); with a real catalog
    every item has one. No usable item at all -> "failed".
    """
    if not record.photo_key:
        look.tryon.status = "skipped"
        return None
    if not garments:
        look.tryon.status = "failed"
        return None
    request = TryOnRequest(
        person_image=str(state.storage.local_path(record.photo_key)),
        garments=[str(BACKEND_ROOT / p.tryon_image) for p in garments],
    )
    try:
        result = await try_on(state.tryon_slots, request)
    except AllProvidersFailed:
        look.tryon.status = "failed"
        return None
    key = f"tryon/{record.user.id}/{look.id}.png"
    dest = state.storage.local_path(key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(shutil.copyfile, result.image, dest)
    look.tryon.status, look.tryon.image_url = "ready", state.storage.url(key)
    return dest


async def _critique(state, record, job: Job, look: Look, items, tryon_path) -> None:
    request = CriticRequest(
        tryon_image=str(tryon_path),
        original_photo=str(state.storage.local_path(record.photo_key)),
        occasion=job.request_text,
        items=[f"{p.name} ({', '.join(p.colors)})" for p in items],
    )
    try:
        result = await judge(state.critic_slots, request)
    except AllProvidersFailed:
        look.critic = CriticOut(status="failed")
        return
    look.critic = CriticOut(
        status="ready",
        score=result.score,
        scores=CriticScoresOut(**result.scores.model_dump()),
        reason=result.reason,
        one_fix=result.one_fix,
    )


async def _safe(coro, what: str) -> None:
    try:
        await coro
    except Exception:
        log.exception("listener.%s failed", what)
