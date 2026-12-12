"""Data store: users, jobs, looks, cart, processed webhook events.

In-memory for development: data resets when the server restarts. A Postgres (Supabase)
implementation replaces this class later; the API routes only call these methods.
"""

import time
import uuid
from dataclasses import dataclass, field

from app.api.schemas import CartItem, Job, Look, User


@dataclass
class UserRecord:
    user: User
    photo_key: str | None = None  # storage key of the normalized full-body photo
    phone: str | None = None  # E.164, for iMessage users
    linq_chat_id: str | None = None


@dataclass
class InMemoryStore:
    users: dict[str, UserRecord] = field(default_factory=dict)
    jobs: dict[str, tuple[str, Job]] = field(default_factory=dict)  # job_id -> (user_id, job)
    cart: dict[str, list[CartItem]] = field(default_factory=dict)  # user_id -> items
    processed_events: set[str] = field(default_factory=set)  # webhook de-duplication
    look_messages: dict[str, tuple[str, str]] = field(default_factory=dict)  # msg -> (user, look)
    delivered: dict[str, list[str]] = field(default_factory=dict)  # user -> look ids, in order
    # Group voting: which message shows which look, and each person's current vote.
    vote_messages: dict[str, tuple[str, str]] = field(default_factory=dict)  # msg -> (job, look)
    votes: dict[str, dict[str, str]] = field(default_factory=dict)  # job -> {voter: look}
    group_jobs: dict[str, str] = field(default_factory=dict)  # group chat -> latest job id
    engaged_until: dict[tuple[str, str], float] = field(default_factory=dict)  # (chat, who)

    # --- users ---
    def get_or_create_user(self, user_id: str) -> UserRecord:
        if user_id not in self.users:
            self.users[user_id] = UserRecord(user=User(id=user_id))
        return self.users[user_id]

    def user_by_phone(self, phone: str) -> UserRecord:
        for record in self.users.values():
            if record.phone == phone:
                return record
        record = self.get_or_create_user(str(uuid.uuid4()))
        record.phone = phone
        return record

    # --- jobs and looks ---
    def add_job(self, user_id: str, job: Job) -> None:
        self.jobs[job.id] = (user_id, job)

    def get_job(self, user_id: str, job_id: str) -> Job | None:
        owner, job = self.jobs.get(job_id, (None, None))
        return job if owner == user_id else None

    def active_job(self, user_id: str) -> Job | None:
        for owner, job in self.jobs.values():
            if owner == user_id and job.status == "working":
                return job
        return None

    def latest_job(self, user_id: str) -> Job | None:
        jobs = [job for owner, job in self.jobs.values() if owner == user_id]
        return max(jobs, key=lambda job: job.created_at, default=None)

    def looks(self, user_id: str) -> list[Look]:
        """All looks for a user, newest first."""
        looks = [
            look for owner, job in self.jobs.values() if owner == user_id for look in job.looks
        ]
        return sorted(looks, key=lambda look: look.created_at, reverse=True)

    def find_look(self, user_id: str, look_id: str) -> Look | None:
        return next((look for look in self.looks(user_id) if look.id == look_id), None)

    # --- cart ---
    def cart_items(self, user_id: str) -> list[CartItem]:
        return self.cart.setdefault(user_id, [])

    # --- iMessage: map sent messages to looks ---
    def remember_look_message(self, message_id: str, user_id: str, look_id: str) -> None:
        self.look_messages[message_id] = (user_id, look_id)

    def look_for_message(self, message_id: str) -> tuple[str, str] | None:
        return self.look_messages.get(message_id)

    def mark_delivered(self, user_id: str, look_id: str) -> None:
        self.delivered.setdefault(user_id, []).append(look_id)

    def last_delivered_look(self, user_id: str) -> Look | None:
        ids = self.delivered.get(user_id) or []
        return self.find_look(user_id, ids[-1]) if ids else None

    # --- group voting ---
    def remember_vote_message(self, message_id: str, job_id: str, look_id: str) -> None:
        self.vote_messages[message_id] = (job_id, look_id)

    def record_vote(self, message_id: str, voter: str) -> bool:
        """One vote per person per session; a new heart moves their vote. False if not a look."""
        target = self.vote_messages.get(message_id)
        if target is None:
            return False
        job_id, look_id = target
        self.votes.setdefault(job_id, {})[voter] = look_id
        return True

    def tally(self, job_id: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for look_id in self.votes.get(job_id, {}).values():
            counts[look_id] = counts.get(look_id, 0) + 1
        return counts

    def job_by_id(self, job_id: str) -> Job | None:
        entry = self.jobs.get(job_id)
        return entry[1] if entry else None

    # --- group conversation window ---
    def engage(self, chat_id: str, who: str, seconds: float, now: float | None = None) -> None:
        self.engaged_until[(chat_id, who)] = (now or time.monotonic()) + seconds

    def is_engaged(self, chat_id: str, who: str, now: float | None = None) -> bool:
        return self.engaged_until.get((chat_id, who), 0.0) > (now or time.monotonic())

    # --- webhook de-duplication ---
    def mark_event_processed(self, event_id: str) -> bool:
        """True the first time an event id is seen; False for retries/duplicates."""
        if event_id in self.processed_events:
            return False
        self.processed_events.add(event_id)
        return True
