"""Small image file helpers shared by try-on adapters.

Adapters send images exactly as given: normalizing happens once at ingest
(see app/images.py), so chained try-on steps are never re-encoded.
For now images are local paths. When we add storage (Supabase), only this file
changes to also accept storage paths / URLs.
"""

import asyncio
import io
import uuid
from pathlib import Path

from PIL import Image

DEFAULT_OUTPUT_DIR = Path("data/tryon")


def _detect_mime(data: bytes) -> str:
    """Mime type from the bytes themselves, not the file name."""
    with Image.open(io.BytesIO(data)) as img:
        return Image.MIME.get(img.format or "", "application/octet-stream")


async def read_image(path: str) -> tuple[bytes, str]:
    """Return (bytes, mime type) for a local image file, unchanged."""
    if path.startswith(("http://", "https://")):
        raise ValueError("URL images aren't supported yet; pass a local path")
    data = await asyncio.to_thread(Path(path).read_bytes)
    return data, await asyncio.to_thread(_detect_mime, data)


async def save_image(data: bytes, provider: str, output_dir: Path, ext: str = "png") -> str:
    """Save generated image bytes under a random name; return the path."""
    path = output_dir / f"{provider}-{uuid.uuid4().hex[:12]}.{ext}"

    def _write() -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    await asyncio.to_thread(_write)
    return str(path)
