from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateUploadStorage(FileSystemStorage):
    """Store uploaded photos outside Django's public static/media folders."""

    def __init__(self, location=None, base_url="/private-uploads/"):
        super().__init__(
            location=location or settings.PRIVATE_MEDIA_ROOT,
            base_url=base_url,
        )


private_upload_storage = PrivateUploadStorage()
