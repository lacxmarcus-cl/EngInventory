"""Image handling (F2): validate -> copy into images\\ -> thumbnail. DB stores only the file NAME."""
import secrets
import shutil
from pathlib import Path
from typing import Tuple

from PIL import Image, UnidentifiedImageError

from .app_logging import log
from .paths import AppPaths

MAX_BYTES = 2 * 1024 * 1024
ALLOWED = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
THUMB_SIZE = (96, 96)


class ImageError(ValueError):
    """User-facing image validation error."""


def validate(src: Path) -> str:
    """Check extension, size and that Pillow can really decode it. Returns normalised extension."""
    src = Path(src)
    if not src.is_file():
        raise ImageError("The selected image file does not exist.")
    ext = src.suffix.lower()
    if ext not in ALLOWED:
        raise ImageError("Only JPG and PNG images are allowed.")
    if src.stat().st_size > MAX_BYTES:
        raise ImageError("Image is larger than 2 MB.")
    try:
        with Image.open(src) as im:
            im.verify()                                       # detects truncated / fake files
        with Image.open(src) as im:
            if im.format != ALLOWED[ext]:
                raise ImageError("File content does not match its extension.")
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageError("The file is not a valid image.") from exc
    return ".jpg" if ext == ".jpeg" else ext


def store(paths: AppPaths, src: Path, item_id: int) -> str:
    """Copy as {ItemID}_{random8}.{ext}, make thumbnail. Returns the stored file name."""
    ext = validate(src)
    name = f"{item_id}_{secrets.token_hex(4)}{ext}"           # random8 => 8 hex chars
    dest, thumb = paths.images / name, paths.thumbnails / name
    try:
        shutil.copy2(src, dest)
        with Image.open(dest) as im:
            im = im.convert("RGB") if ext == ".jpg" else im.convert("RGBA")
            im.thumbnail(THUMB_SIZE)
            im.save(thumb)
    except Exception as exc:
        delete(paths, name)                                   # never leave half-made files behind
        log.exception("image store failed")
        raise ImageError(f"Could not save the image: {exc}") from exc
    return name


def delete(paths: AppPaths, name: str) -> None:
    """Remove image + thumbnail; missing files are ignored. Uses .name to block path traversal."""
    if not name:
        return
    for folder in (paths.images, paths.thumbnails):
        try:
            (folder / Path(name).name).unlink(missing_ok=True)
        except OSError:
            log.warning("could not delete %s", name)


def paths_for(paths: AppPaths, name: str) -> Tuple[Path, Path]:
    n = Path(name).name
    return paths.images / n, paths.thumbnails / n
