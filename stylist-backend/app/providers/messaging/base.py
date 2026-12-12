"""Messaging channel contract (brief 5.2). Adapters: Linq (iMessage) now; WhatsApp/Twilio later."""

from typing import Protocol

from pydantic import BaseModel


class OutboundMessage(BaseModel):
    """What a channel returns after sending: its id lets us match later reactions."""

    message_id: str | None = None
    chat_id: str | None = None


class MessagingChannel(Protocol):
    name: str

    async def send_text(self, chat_id: str, text: str) -> OutboundMessage: ...

    async def send_image(
        self, chat_id: str, image_url: str, caption: str | None = None
    ) -> OutboundMessage: ...

    async def start_typing(self, chat_id: str) -> None: ...

    async def download(self, url: str, max_bytes: int) -> bytes: ...
