"""Fake messaging channel: records what would be sent. Used in tests and local dev."""

import uuid

from app.providers.messaging.base import OutboundMessage


class FakeChannel:
    name = "fake"

    def __init__(self, attachments: dict[str, bytes] | None = None):
        self.sent: list[dict] = []
        self.typing: list[str] = []
        self.attachments = attachments or {}  # url -> bytes for download()

    async def send_text(self, chat_id: str, text: str) -> OutboundMessage:
        return self._record(chat_id, {"text": text})

    async def send_image(
        self, chat_id: str, image_url: str, caption: str | None = None
    ) -> OutboundMessage:
        return self._record(chat_id, {"image": image_url, "text": caption})

    async def start_typing(self, chat_id: str) -> None:
        self.typing.append(chat_id)

    async def download(self, url: str, max_bytes: int) -> bytes:
        return self.attachments[url][:max_bytes]

    def _record(self, chat_id: str, payload: dict) -> OutboundMessage:
        message_id = f"out-{uuid.uuid4().hex[:8]}"
        self.sent.append({"chat_id": chat_id, "message_id": message_id, **payload})
        return OutboundMessage(message_id=message_id, chat_id=chat_id)
