from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import migrations

from students.private_storage import private_upload_storage


def move_item_photos(apps, source_storage, destination_storage):
    Item = apps.get_model("students", "Item")

    for item in Item.objects.exclude(image="").iterator():
        old_name = item.image.name
        if not source_storage.exists(old_name):
            continue
        with source_storage.open(old_name, "rb") as photo:
            new_name = destination_storage.save(old_name, photo)
        item.image.name = new_name
        item.save(update_fields=["image"])
        source_storage.delete(old_name)


def move_photos_to_private_storage(apps, schema_editor):
    public_storage = FileSystemStorage(location=settings.MEDIA_ROOT)
    move_item_photos(apps, public_storage, private_upload_storage)


def restore_photos_to_media(apps, schema_editor):
    public_storage = FileSystemStorage(location=settings.MEDIA_ROOT)
    move_item_photos(apps, private_upload_storage, public_storage)


class Migration(migrations.Migration):
    dependencies = [("students", "0006_alter_handover_proof_image_alter_item_image")]

    operations = [
        migrations.RunPython(move_photos_to_private_storage, restore_photos_to_media),
    ]
