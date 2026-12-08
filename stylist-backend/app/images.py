"""Image ingest: make any incoming image safe and efficient to use, ONCE.

Called where images enter the system (photo upload, catalog import, eval script),
never per provider call. Rules, in order:
  1. Apply the EXIF rotation (phone photos are often stored sideways).
  2. Strip metadata (EXIF can hold GPS location). The color profile is kept.
  3. Shrink only if the long side exceeds max_side_px (never enlarge).
  4. Keep the format family: JPEG stays JPEG (high quality); everything else
     becomes PNG (lossless, keeps transparency).
  5. Only if the result is still over max_bytes, fall back to JPEG
     (transparency flattened onto white, like a normal product shot).
"""

import io

from PIL import Image, ImageOps
from pydantic import BaseModel, Field


class ImagePolicy(BaseModel):
    max_side_px: int = Field(default=2048, gt=0)
    max_bytes: int = Field(default=8_000_000, gt=0)  # Google VTO limit is 10 MB
    jpeg_quality: int = Field(default=95, ge=1, le=100)


def _has_alpha(img: Image.Image) -> bool:
    return img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)


def _encode(img: Image.Image, fmt: str, policy: ImagePolicy, icc: bytes | None) -> bytes:
    out = io.BytesIO()
    extra = {"icc_profile": icc} if icc else {}
    if fmt == "JPEG":
        img.save(out, format="JPEG", quality=policy.jpeg_quality, **extra)
    else:
        img.save(out, format="PNG", **extra)
    return out.getvalue()


def _flatten_on_white(img: Image.Image) -> Image.Image:
    rgba = img.convert("RGBA")
    background = Image.new("RGB", rgba.size, "white")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def normalize_image(data: bytes, policy: ImagePolicy | None = None) -> tuple[bytes, str]:
    """Return (image bytes, mime type) following the rules above."""
    policy = policy or ImagePolicy()
    with Image.open(io.BytesIO(data)) as src:
        source_format = src.format
        icc = src.info.get("icc_profile")
        img = ImageOps.exif_transpose(src)  # always returns a new image

    img.thumbnail((policy.max_side_px, policy.max_side_px))  # only ever shrinks
    alpha = _has_alpha(img)
    img = img.convert("RGBA" if alpha else "RGB")
    img.info = {}  # drop EXIF/text metadata; ICC profile is passed explicitly

    if source_format == "JPEG" and not alpha:
        return _encode(img, "JPEG", policy, icc), "image/jpeg"

    png = _encode(img, "PNG", policy, icc)
    if len(png) <= policy.max_bytes:
        return png, "image/png"

    flat = _flatten_on_white(img) if alpha else img
    return _encode(flat, "JPEG", policy, icc), "image/jpeg"
