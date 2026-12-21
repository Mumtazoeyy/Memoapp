import os
from io import BytesIO
from django.core.files.base import ContentFile
from PIL import Image, ImageOps


def to_webp_content(image_field, max_size=(600, 900), quality=78):
    if not image_field:
        return None

    name = (getattr(image_field, "name", "") or "").strip()
    if not name or name.lower().startswith(("http://", "https://")):
        return None
    if name.lower().endswith(".webp"):
        return None

    try:
        image_field.seek(0)
    except (AttributeError, OSError, ValueError):
        pass

    try:
        with Image.open(image_field) as img:
            img = ImageOps.exif_transpose(img)

            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
            else:
                img = img.convert("RGB")

            img.thumbnail(max_size, Image.Resampling.LANCZOS)

            buffer = BytesIO()
            save_kwargs = {"format": "WEBP", "quality": quality, "method": 4}
            if img.mode != "RGBA":
                save_kwargs["optimize"] = True

            img.save(buffer, **save_kwargs)
            buffer.seek(0)

            base_name = os.path.basename(name)
            stem = base_name.rsplit(".", 1)[0] if "." in base_name else base_name
            return f"{stem or 'image'}.webp", ContentFile(buffer.read())
    except (OSError, ValueError):
        return None