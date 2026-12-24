import io
import uuid
from typing import BinaryIO

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings
from app.core.errors import InvalidInput

POST_IMAGE_SIZE = 1600
AVATAR_SIZE = 400
MEDIA_URL = "/media"


def save_image(upload: BinaryIO, max_side: int, *, square: bool = False) -> str:
    """Check an upload, re-encode it as WebP and return the stored file name.

    Re-encoding drops anything hidden in the file, including the GPS position
    phones write into photos.
    """
    settings = get_settings()
    data = upload.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        limit = settings.max_upload_bytes // (1024 * 1024)
        raise InvalidInput(f"That image is too large. The limit is {limit} MB.")

    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
            # The size comes from the header, so this runs before any pixels are decoded.
            if source.width * source.height > settings.max_image_pixels:
                raise InvalidInput("That image has too many pixels. Try a smaller one.")
            image = _prepare(source, max_side, square)
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise InvalidInput("That file isn't a usable JPEG, PNG or WebP image.") from exc

    name = f"{uuid.uuid4().hex}.webp"
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    image.save(settings.media_dir / name, "WEBP", quality=85)
    return name


def _prepare(source: Image.Image, max_side: int, square: bool) -> Image.Image:
    profile = source.info.get("icc_profile") if source.mode in ("RGB", "RGBA") else None
    image = ImageOps.exif_transpose(source)
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba)
    else:
        image = image.convert("RGB")
    if square:
        image = ImageOps.fit(image, (max_side, max_side))
    else:
        image.thumbnail((max_side, max_side))
    image.info = {"icc_profile": profile} if profile else {}
    return image


def delete_image(name: str | None) -> None:
    if name:
        (get_settings().media_dir / name).unlink(missing_ok=True)


def image_url(name: str | None) -> str | None:
    return f"{MEDIA_URL}/{name}" if name else None
