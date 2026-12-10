from django.db import migrations


def create_default_policy(apps, schema_editor):
    RetentionPolicy = apps.get_model("students", "RetentionPolicy")
    RetentionPolicy.objects.get_or_create(pk=1, defaults={"unclaimed_days": 90})


class Migration(migrations.Migration):
    dependencies = [("students", "0007_move_item_photos_to_private_storage")]

    operations = [
        migrations.RunPython(create_default_policy, migrations.RunPython.noop),
    ]
