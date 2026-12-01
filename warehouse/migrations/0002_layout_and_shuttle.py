"""Create the fixed 5x5 layout and the single shuttle.

These rows are part of the schema, not demo data: every database, fresh or hosted, needs
them. The migration is idempotent (get_or_create) and its reverse leaves rows in place,
because pallets may reference them.
"""
from django.db import migrations

COLUMNS = "ABCDE"
ROWS = range(1, 6)


def create_layout(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    Shuttle = apps.get_model("warehouse", "Shuttle")
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            Location.objects.get_or_create(
                code=code,
                defaults={"column": column, "row": row, "is_transfer_point": code == "A1"},
            )
    Shuttle.objects.get_or_create(
        identifier="SHUTTLE-01", defaults={"status": "IDLE", "battery_pct": 87}
    )


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]

    operations = [migrations.RunPython(create_layout, migrations.RunPython.noop)]
