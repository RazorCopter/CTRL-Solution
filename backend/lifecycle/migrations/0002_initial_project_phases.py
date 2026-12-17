"""Migrazione dati iniziale delle fasi del ciclo di vita (M6.B1, Q6)."""

from __future__ import annotations

from django.db import migrations


def _initial_phase(status: str, has_executed_session: bool) -> str:
    if status == "CHIUSO":
        return "CHIUSURA"
    if status == "IN_CHIUSURA":
        return "GO_LIVE"
    if status in ("ATTIVO", "SOSPESO"):
        return "REALIZZAZIONE" if has_executed_session else "ANALISI"
    return "INTAKE"


def populate_initial_phases(apps, schema_editor) -> None:
    Project = apps.get_model("projects", "Project")
    VerificationSession = apps.get_model("assessments", "VerificationSession")
    ProjectPhaseTransition = apps.get_model("lifecycle", "ProjectPhaseTransition")

    executed_project_ids = set(
        VerificationSession.objects.filter(status="ESEGUITA").values_list("project_id", flat=True)
    )
    already_migrated_ids = set(
        ProjectPhaseTransition.objects.filter(notes="Migrazione iniziale").values_list(
            "project_id", flat=True
        )
    )

    for project in Project.objects.all().iterator():
        target_phase = _initial_phase(project.status, project.pk in executed_project_ids)
        if project.lifecycle_phase != target_phase:
            Project.objects.filter(pk=project.pk).update(lifecycle_phase=target_phase)
        if project.pk not in already_migrated_ids:
            ProjectPhaseTransition.objects.create(
                project_id=project.pk,
                from_phase="",
                to_phase=target_phase,
                gate_outcome="NA",
                notes="Migrazione iniziale",
            )


def reverse_initial_phases(apps, schema_editor) -> None:
    Project = apps.get_model("projects", "Project")
    ProjectPhaseTransition = apps.get_model("lifecycle", "ProjectPhaseTransition")

    migrated_ids = list(
        ProjectPhaseTransition.objects.filter(notes="Migrazione iniziale").values_list(
            "project_id", flat=True
        )
    )
    ProjectPhaseTransition.objects.filter(notes="Migrazione iniziale").delete()
    if migrated_ids:
        Project.objects.filter(pk__in=migrated_ids).update(lifecycle_phase="INTAKE")


class Migration(migrations.Migration):
    dependencies = [
        ("lifecycle", "0001_initial"),
        ("projects", "0004_historicalproject_intake_priority_and_more"),
        ("assessments", "0003_historicalverificationsession_lifecycle_phase_and_more"),
    ]

    operations = [
        migrations.RunPython(populate_initial_phases, reverse_initial_phases),
    ]
