from io import BytesIO
from pathlib import Path

from django import forms
from django.core.files.base import ContentFile
from django.utils.text import slugify
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_IMAGE_SIZE = (1600, 1600)
SUPPORTED_FORMATS = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}


def resize_and_clean_upload(upload):
    """Resize a photo and save a new copy without its EXIF metadata."""
    upload.seek(0)

    try:
        with Image.open(upload) as original:
            image_format = original.format
            if image_format not in SUPPORTED_FORMATS:
                raise forms.ValidationError("Upload a JPEG, PNG, or WebP photo.")
            if getattr(original, "is_animated", False):
                raise forms.ValidationError("Animated images are not supported. Upload a still photo.")

            image = ImageOps.exif_transpose(original)
            image.thumbnail(MAX_IMAGE_SIZE, Image.Resampling.LANCZOS)

            options = {}
            if image_format == "JPEG":
                image = image.convert("RGB")
                options = {"quality": 85, "optimize": True}
            elif image_format == "PNG":
                options = {"optimize": True}
            elif image_format == "WEBP":
                options = {"quality": 85, "method": 6}

            output = BytesIO()
            image.save(output, format=image_format, **options)
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise forms.ValidationError("This photo could not be processed. Try another image.") from error

    extension = SUPPORTED_FORMATS[image_format]
    base_name = slugify(Path(upload.name).stem) or "item-photo"
    cleaned_file = ContentFile(output.getvalue(), name=f"{base_name}.{extension}")
    upload.seek(0)
    return cleaned_file
