import io

from PIL import Image

from app.images import ImagePolicy, normalize_image


def encode(img: Image.Image, fmt: str, **kwargs) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


def decode(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img.load()
    return img


def exif_with(tag: int, value) -> Image.Exif:
    exif = Image.Exif()
    exif[tag] = value
    return exif


def test_png_stays_lossless_png_and_is_shrunk():
    src = Image.new("RGB", (3000, 4000), (10, 120, 200))
    data, mime = normalize_image(encode(src, "PNG"))
    out = decode(data)
    assert (mime, out.format) == ("image/png", "PNG")
    assert out.size == (1536, 2048)  # long side capped, aspect ratio kept
    assert out.getpixel((10, 10)) == (10, 120, 200)  # lossless: exact pixels


def test_jpeg_stays_jpeg():
    data, mime = normalize_image(encode(Image.new("RGB", (100, 100)), "JPEG"))
    assert (mime, decode(data).format) == ("image/jpeg", "JPEG")


def test_small_images_are_never_enlarged():
    data, _ = normalize_image(encode(Image.new("RGB", (300, 400)), "PNG"))
    assert decode(data).size == (300, 400)


def test_oversized_png_falls_back_to_jpeg_on_white():
    noisy = Image.effect_noise((800, 800), 100).convert("RGBA")  # compresses badly
    policy = ImagePolicy(max_bytes=50_000)
    data, mime = normalize_image(encode(noisy, "PNG"), policy)
    assert mime == "image/jpeg"
    assert decode(data).mode == "RGB"  # transparency flattened


def test_transparent_product_png_keeps_transparency():
    product = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
    data, mime = normalize_image(encode(product, "PNG"))
    assert mime == "image/png"
    assert decode(data).getpixel((5, 5))[3] == 0  # still transparent


def test_exif_rotation_applied_and_metadata_stripped():
    # Stored landscape with "rotate 90" (orientation 6) and a GPS-like tag.
    src = Image.new("RGB", (300, 200))
    exif = exif_with(0x0112, 6)
    exif[0x010F] = "PhoneMaker"  # camera make, stands in for GPS/personal metadata
    for fmt in ("JPEG", "PNG"):
        data, _ = normalize_image(encode(src, fmt, exif=exif))
        out = decode(data)
        assert out.size == (200, 300), fmt  # now portrait
        assert not out.getexif(), fmt  # no metadata left
