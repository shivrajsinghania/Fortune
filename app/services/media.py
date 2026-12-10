import io
import logging
import os
import uuid
import cloudinary
import cloudinary.uploader
from flask import current_app
from PIL import Image, ImageFile, ImageOps
from werkzeug.utils import secure_filename

ImageFile.LOAD_TRUNCATED_IMAGES = True

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}
MAX_IMAGE_DIMENSION = 1440


def _validate_extension(filename: str) -> tuple[str, str]:
    safe_name = secure_filename(filename or "")
    if "." not in safe_name:
        raise ValueError("Invalid file type")
    ext = safe_name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Invalid file type")
    return safe_name, ext


def _cloudinary_configured() -> bool:
    cfg = current_app.config
    if cfg.get("FORCE_LOCAL_UPLOADS"):
        return False
    return bool(cfg.get("CLOUD_NAME") and cfg.get("API_KEY") and cfg.get("API_SECRET"))


def _process_image(file_storage, ext: str) -> tuple[io.BytesIO, str]:
    """Validate, auto-orient, resize (max 1440px), and compress an uploaded image."""
    try:
        file_storage.stream.seek(0)
        raw_bytes = file_storage.stream.read()
    except Exception as exc:
        raise ValueError("Invalid image file") from exc

    if not raw_bytes:
        raise ValueError("Empty image file")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()
    except Exception as exc:
        raise ValueError("Invalid image file") from exc

    # Preserve animated GIFs without flattening frames
    if ext == "gif" and getattr(img, "is_animated", False):
        return io.BytesIO(raw_bytes), "gif"

    img = ImageOps.exif_transpose(img)
    if max(img.size) > MAX_IMAGE_DIMENSION:
        img.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    if ext in ("jpg", "jpeg"):
        if img.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[3])
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")
        img.save(out, format="JPEG", quality=85, optimize=True)
        out_ext = "jpg"
    elif ext == "webp":
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        img.save(out, format="WEBP", quality=85, method=4)
        out_ext = "webp"
    else:
        if img.mode not in ("RGB", "RGBA", "P", "L"):
            img = img.convert("RGBA")
        img.save(out, format="PNG", optimize=True)
        out_ext = "png"

    out.seek(0)
    return out, out_ext


def upload_image(file_storage) -> tuple[str, str]:
    """Validate, compress, and upload image to Cloudinary if active, else save under static/uploads/."""
    safe_name, ext = _validate_extension(file_storage.filename)
    processed_buf, out_ext = _process_image(file_storage, ext)

    if _cloudinary_configured():
        try:
            cloudinary.config(
                cloud_name=current_app.config["CLOUD_NAME"],
                api_key=current_app.config["API_KEY"],
                api_secret=current_app.config["API_SECRET"],
            )
            processed_buf.seek(0)
            result = cloudinary.uploader.upload(processed_buf)
            return result["secure_url"], result["public_id"]
        except Exception as exc:
            logger.warning("Cloudinary upload failed (%s); falling back to local storage.", exc)

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    stem = safe_name.rsplit(".", 1)[0] or "image"
    stored_name = f"{uuid.uuid4().hex}_{stem}.{out_ext}"
    file_path = os.path.join(upload_dir, stored_name)
    processed_buf.seek(0)
    with open(file_path, "wb") as f:
        f.write(processed_buf.getvalue())
    return f"/static/uploads/{stored_name}", f"local:{stored_name}"


def upload_images(file_list) -> list[tuple[str, str]]:
    """Upload multiple image files, cleaning up on partial failure."""
    uploaded: list[tuple[str, str]] = []
    valid_files = [f for f in (file_list or []) if f and getattr(f, "filename", None)]
    try:
        for file_storage in valid_files:
            uploaded.append(upload_image(file_storage))
    except Exception:
        delete_images([pid for _, pid in uploaded])
        raise
    return uploaded


def delete_image(public_id: str | None) -> None:
    """Remove an uploaded image from local storage or Cloudinary."""
    if not public_id:
        return

    if public_id.startswith("local:"):
        filename = public_id.split("local:", 1)[1]
        upload_dir = current_app.config["UPLOAD_FOLDER"]
        target = os.path.join(upload_dir, filename)
        if os.path.isfile(target):
            try:
                os.remove(target)
            except OSError as exc:
                logger.warning("Local file delete failed: %s", exc)
        return

    if _cloudinary_configured():
        try:
            cloudinary.config(
                cloud_name=current_app.config["CLOUD_NAME"],
                api_key=current_app.config["API_KEY"],
                api_secret=current_app.config["API_SECRET"],
            )
            cloudinary.uploader.destroy(public_id)
        except Exception as exc:
            logger.warning("Cloudinary delete failed: %s", exc)


def delete_images(public_ids) -> None:
    """Remove multiple uploaded images."""
    if not public_ids:
        return
    for pid in public_ids:
        delete_image(pid)
