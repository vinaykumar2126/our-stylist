"""Linq iMessage channel.

Docs checked 2026-12-11: docs.linqapp.com (iMessage API v3: quickstart, sending messages,
attachments, webhooks, reactions, typing indicators, rate limits).
  - Base URL https://api.linqapp.com/api/partner/v3, auth `Authorization: Bearer <token>`.
  - Reply in an existing chat: POST /chats/{chatId}/messages, body {"message": {"parts": [...]}}.
    (The quickstart shows the body without the "message" wrapper; the API reference wraps it.
    We follow the reference. Verify on the first live send.)
  - Parts: {"type": "text", "value": ...}; {"type": "media", "url": <public https, <=10 MB>}.
    No two consecutive text parts in one message.
  - Typing: POST /chats/{chatId}/typing (iMessage only, ~90 s).
  - Rate limit: 30 messages / 60 s per sender-recipient pair (429 + Retry-After).
  - Optional message.idempotency_key (<=255 chars) makes retried sends safe.

Privacy: messages and try-on images pass through Linq. Inbound media URLs are on
cdn.linqapp.com. Check Linq's retention terms before launch.
"""

import uuid

import httpx

from app.providers.errors import ProviderError, ProviderRejected, ProviderTimeout
from app.providers.messaging.base import OutboundMessage


class LinqChannel:
    name = "linq"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_s: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,  # tests inject a mock transport
    ):
        if not api_key:
            raise ValueError("LINQ_API_KEY is not set")
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
            transport=transport,
        )

    async def _post(self, path: str, body: dict | None = None) -> dict:
        try:
            resp = await self._client.post(path, json=body)
        except httpx.TimeoutException as e:
            raise ProviderTimeout(self.name, f"POST {path} timed out") from e
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"POST {path}: {type(e).__name__}") from e
        if resp.status_code in (400, 403, 404, 422):
            raise ProviderRejected(self.name, f"POST {path} -> HTTP {resp.status_code}")
        if resp.status_code >= 300:
            raise ProviderError(self.name, f"POST {path} -> HTTP {resp.status_code}")
        return resp.json() if resp.content else {}

    async def _send(self, chat_id: str, parts: list[dict]) -> OutboundMessage:
        body = {"message": {"parts": parts, "idempotency_key": uuid.uuid4().hex}}
        data = await self._post(f"/chats/{chat_id}/messages", body)
        message = data.get("message") if isinstance(data.get("message"), dict) else data
        return OutboundMessage(message_id=message.get("id"), chat_id=chat_id)

    async def send_text(self, chat_id: str, text: str) -> OutboundMessage:
        return await self._send(chat_id, [{"type": "text", "value": text[:10_000]}])

    async def send_image(
        self, chat_id: str, image_url: str, caption: str | None = None
    ) -> OutboundMessage:
        parts: list[dict] = [{"type": "media", "url": image_url}]
        if caption:
            parts.append({"type": "text", "value": caption[:10_000]})
        return await self._send(chat_id, parts)

    async def start_typing(self, chat_id: str) -> None:
        try:
            await self._post(f"/chats/{chat_id}/typing")
        except ProviderError:
            pass  # cosmetic only: never let a typing indicator break a reply

    async def download(self, url: str, max_bytes: int) -> bytes:
        """Fetch an inbound attachment (cdn.linqapp.com), refusing anything too large."""
        if not url.startswith("https://"):
            raise ProviderRejected(self.name, "attachment URL must be https")
        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                async with client.stream("GET", url) as resp:
                    if resp.status_code != 200:
                        raise ProviderError(
                            self.name, f"attachment download HTTP {resp.status_code}"
                        )
                    data = bytearray()
                    async for chunk in resp.aiter_bytes():
                        data += chunk
                        if len(data) > max_bytes:
                            raise ProviderRejected(self.name, "attachment too large")
                    return bytes(data)
        except httpx.HTTPError as e:
            raise ProviderError(self.name, f"attachment download: {type(e).__name__}") from e
