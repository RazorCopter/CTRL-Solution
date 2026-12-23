"""M12 T1: archivia gli intake già respinti (triage RIFIUTATA) rimasti non archiviati.

Dopo questa migrazione `triage_intake` archivia automaticamente i nuovi respinti; qui si sana
lo storico, così `compute_lifecycle_dashboard` smette di contarli. Reversibile come no-op.
"""

from django.db import migrations
from django.utils import timezone


def archive_rejected_intakes(apps, schema_editor):
    Project = apps.get_model("projects", "Project")
    Project.objects.filter(triage_status="RIFIUTATA", archived=False).update(
        archived=True,
        archived_at=timezone.now(),
        archived_reason="Intake respinto (migrazione M12)",
        archived_by_username="",
        archived_by_name="",
        managed_in_app=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0006_historicalproject_subproject_name_and_more"),
    ]

    operations = [
        migrations.RunPython(archive_rejected_intakes, migrations.RunPython.noop),
    ]
