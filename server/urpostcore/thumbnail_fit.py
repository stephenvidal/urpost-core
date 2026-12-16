"""Prepare raster images before hashing and storing them. Leave recordings streamed."""
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageOps

LIMIT = 2_000_000
MAX_INPUT = 64 * 1024 * 1024
TYPES = {"image/jpeg": "JPEG", "image/png": "PNG"}
SUFFIXES = {".jpeg", ".jpg", ".png", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".gif"}


def convert(data: bytes, mime: str) -> tuple[bytes, str]:
    """Keep compliant bytes intact. For other inputs measure every encoded result."""
    if len(data) < LIMIT and mime in TYPES:
        return data, mime
    if len(data) > MAX_INPUT:
        raise HTTPException(413, "Choose an image up to 64 MiB.")
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF", "AVIF"]) as src:
            if src.width * src.height > 40_000_000 or (mime in TYPES and src.format != TYPES[mime]):
                raise ValueError
            ImageOps.exif_transpose(src, in_place=True)
            alpha = "A" in src.getbands() or "transparency" in src.info
            pic = src.convert("RGBA" if alpha else "RGB")
            if alpha and pic.getchannel("A").getextrema()[0] == 255:
                pic = pic.convert("RGB")
                alpha = False
        pic.info.clear()
        pic.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
        if not alpha and mime == "image/png":
            out = BytesIO()
            pic.save(out, "PNG")
            if out.tell() < LIMIT:
                return out.getvalue(), "image/png"
        while True:
            for quality in (92, 84, 76, 68) if not alpha else (0,):
                out = BytesIO()
                if alpha:
                    pic.save(out, "PNG")
                else:
                    pic.save(out, "JPEG", quality=quality)
                if out.tell() < LIMIT:
                    return out.getvalue(), "image/png" if alpha else "image/jpeg"
            pic.thumbnail((max(1, pic.width * 3 // 4), max(1, pic.height * 3 // 4)), Image.Resampling.LANCZOS)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose a readable picture up to 40 megapixels.") from None


def prepare(stream, size, kind, filename, mime):
    """Return replacement bytes only when needed, keeping resumable parts untouched."""
    original_mime = mime
    mime = mime.split(";")[0].lower()
    if kind != "image" and not mime.startswith("image/") and not (
            mime == "application/octet-stream" and Path(filename).suffix.lower() in SUFFIXES):
        return None, filename, original_mime
    if size < LIMIT and mime in TYPES:
        return None, filename, mime
    if size > MAX_INPUT:
        raise HTTPException(413, "Choose an image up to 64 MiB.")
    data, mime = convert(stream.read(MAX_INPUT + 1), mime)
    ext = ".png" if mime == "image/png" else ".jpg"
    return data, Path(filename).stem[:295] + ext, mime
