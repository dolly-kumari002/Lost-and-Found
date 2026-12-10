from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


CATEGORIES = [
    "Accessories",
    "Bags",
    "Books & stationery",
    "Clothing",
    "Documents",
    "Electronics",
    "Eyewear",
    "ID cards",
    "Keys",
    "Money & wallets",
    "Sports equipment",
    "Water bottles",
    "Other",
]

LOCATIONS = {
    "Academic & Administration": [
        "Academic Block",
        "Admission Block",
        "Administrative Block (Block 29)",
        "Chancellor's Office (Block 30)",
        "Block 34 Tech Center",
        "Central Innovation Labs",
        "Central Instrumentation Facility",
        "Google Lab",
        "I-MAC Lab",
        "E-Cell Logic Room",
        "Space Centre",
        "Innovation Studio",
        "Lecture Theatre",
        "TV News Studio",
    ],
    "Events & Culture": [
        "Shanti Devi Mittal Auditorium",
        "Baldev Raj Mittal Unipolis",
        "Uni-Auditorium",
    ],
    "Student Residences": [
        "Girls Hostel",
        "Boys Residence",
        "Hostel Mess",
        "Laundry Service",
    ],
    "Sports & Recreation": [
        "Indoor Sports Stadium",
        "Indoor Swimming Pool",
        "Badminton Court",
        "Shooting Arena",
        "Rugby Field",
        "Boxing Ring",
        "Football Field",
        "Kabaddi Ground",
        "Fitness Center",
    ],
    "Food, Shopping & Services": [
        "Uni-Mall",
        "Cafe Coffee Day Outlet",
        "Lovely Sweets Outlet",
        "Utility Center",
        "Banking Services",
    ],
    "Health Services": ["Uni-Hospital"],
}


def seed_taxonomy_and_move_items(apps, schema_editor):
    Item = apps.get_model("students", "Item")
    ItemCategory = apps.get_model("students", "ItemCategory")
    Location = apps.get_model("students", "Location")

    for category_name in CATEGORIES:
        ItemCategory.objects.get_or_create(name=category_name)

    for group_name, place_names in LOCATIONS.items():
        group, _ = Location.objects.get_or_create(name=group_name, parent=None)
        for place_name in place_names:
            Location.objects.get_or_create(name=place_name, parent=group)

    for item in Item.objects.all().iterator():
        category_name = (item.category or "Other").strip()[:80] or "Other"
        category = ItemCategory.objects.filter(name__iexact=category_name).first()
        if category is None:
            category = ItemCategory.objects.create(name=category_name)

        location_name = (item.location or "Campus").strip()[:120] or "Campus"
        location = Location.objects.filter(name__iexact=location_name).first()
        if location is None:
            location = Location.objects.create(name=location_name)

        item.category_new_id = category.id
        item.location_new_id = location.id
        item.save(update_fields=["category_new", "location_new"])


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ItemCategory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"ordering": ["name"], "verbose_name_plural": "item categories"},
        ),
        migrations.CreateModel(
            name="Location",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("is_active", models.BooleanField(default=True)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="children", to="students.location")),
            ],
            options={"ordering": ["name"], "unique_together": {("name", "parent")}},
        ),
        migrations.AddField(
            model_name="item",
            name="category_new",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="temporary_items", to="students.itemcategory"),
        ),
        migrations.AddField(
            model_name="item",
            name="location_new",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="temporary_items", to="students.location"),
        ),
        migrations.RunPython(seed_taxonomy_and_move_items, migrations.RunPython.noop),
        migrations.RemoveField(model_name="item", name="category"),
        migrations.RemoveField(model_name="item", name="location"),
        migrations.RenameField(model_name="item", old_name="category_new", new_name="category"),
        migrations.RenameField(model_name="item", old_name="location_new", new_name="location"),
        migrations.AlterField(
            model_name="item",
            name="category",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="items", to="students.itemcategory"),
        ),
        migrations.AlterField(
            model_name="item",
            name="location",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="items", to="students.location"),
        ),
        migrations.CreateModel(
            name="MatchSuggestion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("score", models.PositiveSmallIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("found_item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="found_matches", to="students.item")),
                ("lost_item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lost_matches", to="students.item")),
            ],
            options={"ordering": ["-score", "-created_at"], "unique_together": {("lost_item", "found_item")}},
        ),
    ]
