"""Add Health ID, contact phone, and the hospital access log.

`health_id` is added nullable first, filled with a unique value per row, then
tightened to unique — adding a unique field with a callable default straight
away would give every existing row the same value on some databases.
"""

import secrets

import django.db.models.deletion
from django.db import migrations, models

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _new_health_id() -> str:
    return "ST-" + "".join(secrets.choice(ALPHABET) for _ in range(8))


def fill_health_ids(apps, schema_editor):
    EmergencyCard = apps.get_model("emergency", "EmergencyCard")
    seen: set[str] = set()

    for card in EmergencyCard.objects.all().only("pk", "health_id"):
        code = _new_health_id()
        while code in seen:
            code = _new_health_id()
        seen.add(code)
        EmergencyCard.objects.filter(pk=card.pk).update(health_id=code)


class Migration(migrations.Migration):

    dependencies = [
        ("emergency", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="emergencycard",
            name="health_id",
            field=models.CharField(max_length=12, null=True, blank=True, db_index=True),
        ),
        migrations.AddField(
            model_name="emergencycard",
            name="phone",
            field=models.CharField(
                max_length=32,
                blank=True,
                db_index=True,
                help_text="The number a hospital may already have on file. Never shown publicly.",
            ),
        ),
        migrations.RunPython(fill_health_ids, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="emergencycard",
            name="health_id",
            field=models.CharField(
                max_length=12,
                unique=True,
                default="",
                editable=False,
                db_index=True,
            ),
            preserve_default=False,
        ),
        migrations.CreateModel(
            name="AccessLog",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "method",
                    models.CharField(
                        choices=[
                            ("scan", "QR scan"),
                            ("health_id", "Health ID lookup"),
                            ("phone", "Phone lookup"),
                            ("name", "Name search"),
                        ],
                        default="scan",
                        max_length=20,
                    ),
                ),
                ("happened_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("region_hint", models.CharField(blank=True, max_length=64)),
                (
                    "card",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="access_logs",
                        to="emergency.emergencycard",
                    ),
                ),
            ],
            options={
                "verbose_name": "card access",
                "ordering": ["-happened_at"],
            },
        ),
    ]
