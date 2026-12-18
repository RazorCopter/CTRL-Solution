"""Routing API v1."""

from __future__ import annotations

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from api import (
    admin_views,
    auth_views,
    catalog_views,
    deliverable_views,
    effort_views,
    governance_views,
    import_views,
    kpi_views,
    lifecycle_views,
    project_views,
    raid_views,
    report_views,
    system_views,
    views,
)

router = DefaultRouter(trailing_slash=False)
router.register("registry/suppliers", views.SupplierViewSet, basename="supplier")
router.register("registry/offices", views.ChangeOfficeViewSet, basename="office")
router.register("registry/persons", views.PersonViewSet, basename="person")
router.register("registry/applications", views.ApplicationCIViewSet, basename="application-ci")
router.register("intake", lifecycle_views.IntakeViewSet, basename="intake")
router.register("stakeholders", lifecycle_views.ProjectStakeholderDetailViewSet, basename="stakeholder")
router.register("designs", deliverable_views.SolutionDesignViewSet, basename="design")
router.register("adrs", deliverable_views.ArchitecturalDecisionViewSet, basename="adr")
router.register("integrations", deliverable_views.ProjectIntegrationViewSet, basename="integration")
router.register("derogations", deliverable_views.StandardDerogationViewSet, basename="derogation")
router.register("raid", raid_views.RaidItemViewSet, basename="raid")
router.register("minutes", raid_views.MeetingMinuteViewSet, basename="minute")
router.register("effort/entries", effort_views.EffortEntryViewSet, basename="effort-entry")
router.register("catalog/versions", catalog_views.CatalogVersionViewSet, basename="catalog-version")
router.register("catalog/definitions", catalog_views.CatalogDefinitionViewSet, basename="catalog-definition")
router.register("registry/architects", project_views.ArchitectViewSet, basename="architect")
router.register("projects", project_views.ProjectViewSet, basename="project")
router.register("sessions", project_views.SessionViewSet, basename="session")
router.register("assessments", project_views.AssessmentViewSet, basename="assessment")
router.register("evidences", project_views.EvidenceViewSet, basename="evidence")
router.register("debts", governance_views.DebtViewSet, basename="debt")
router.register("board", governance_views.BoardViewSet, basename="board")
router.register("imports/batches", import_views.ImportBatchViewSet, basename="import-batch")
router.register("imports/anomalies", views.ImportAnomalyViewSet, basename="import-anomaly")
router.register("reports", report_views.ReportViewSet, basename="report")

urlpatterns = [
    path("auth/login", auth_views.LoginView.as_view(), name="login"),
    path("auth/logout", auth_views.LogoutView.as_view(), name="logout"),
    path("auth/session", auth_views.SessionView.as_view(), name="session"),
    path("auth/redmine-settings", auth_views.RedmineSettingsView.as_view(), name="redmine-settings"),
    path(
        "auth/redmine-settings/test",
        auth_views.RedmineSettingsTestView.as_view(),
        name="redmine-settings-test",
    ),
    path("admin/users", admin_views.UserRolesView.as_view(), name="admin-users"),
    path("admin/users/<int:pk>", admin_views.UserDetailView.as_view(), name="admin-user-detail"),
    path(
        "admin/users/<int:pk>/password",
        admin_views.UserPasswordView.as_view(),
        name="admin-user-password",
    ),
    path(
        "admin/roles/capabilities",
        admin_views.RoleCapabilitiesView.as_view(),
        name="admin-role-capabilities",
    ),
    path("admin/audit", admin_views.AuditLogView.as_view(), name="admin-audit"),
    path("kpi/dashboard", kpi_views.DashboardView.as_view(), name="kpi-dashboard"),
    path("kpi/lifecycle", kpi_views.LifecycleDashboardView.as_view(), name="kpi-lifecycle"),
    path("kpi/settings", kpi_views.SettingsView.as_view(), name="kpi-settings"),
    # M6.B2: ciclo di vita, fasi, gate, assegnazioni e stakeholder
    path(
        "projects/<uuid:project_id>/lifecycle",
        lifecycle_views.ProjectLifecycleDetailView.as_view(),
        name="project-lifecycle",
    ),
    path(
        "projects/<uuid:project_id>/phase/advance",
        lifecycle_views.ProjectPhaseAdvanceView.as_view(),
        name="project-phase-advance",
    ),
    path(
        "projects/<uuid:project_id>/phase/revert",
        lifecycle_views.ProjectPhaseRevertView.as_view(),
        name="project-phase-revert",
    ),
    path(
        "projects/<uuid:project_id>/gates/<str:gate_code>",
        lifecycle_views.ProjectGateEvaluateView.as_view(),
        name="project-gate-evaluate",
    ),
    path(
        "projects/<uuid:project_id>/assignments",
        lifecycle_views.ProjectAssignmentView.as_view(),
        name="project-assignments",
    ),
    path(
        "projects/<uuid:project_id>/stakeholders",
        lifecycle_views.ProjectStakeholderListCreateView.as_view(),
        name="project-stakeholders",
    ),
    path(
        "lifecycle/phases/bulk-correct",
        lifecycle_views.BulkPhaseCorrectView.as_view(),
        name="lifecycle-phases-bulk-correct",
    ),
    # M7.B1: deliverable architetturali
    path(
        "projects/<uuid:project_id>/designs",
        deliverable_views.ProjectSolutionDesignListCreateView.as_view(),
        name="project-designs",
    ),
    path(
        "projects/<uuid:project_id>/adrs",
        deliverable_views.ProjectAdrListCreateView.as_view(),
        name="project-adrs",
    ),
    path(
        "projects/<uuid:project_id>/integrations",
        deliverable_views.ProjectIntegrationListCreateView.as_view(),
        name="project-integrations",
    ),
    path(
        "projects/<uuid:project_id>/derogations",
        deliverable_views.ProjectDerogationListCreateView.as_view(),
        name="project-derogations",
    ),
    # M7.B3: RAID log, verbali e timeline progetto
    path(
        "projects/<uuid:project_id>/raid",
        raid_views.ProjectRaidListCreateView.as_view(),
        name="project-raid",
    ),
    path(
        "projects/<uuid:project_id>/minutes",
        raid_views.ProjectMinuteListCreateView.as_view(),
        name="project-minutes",
    ),
    path(
        "projects/<uuid:project_id>/timeline",
        raid_views.ProjectTimelineView.as_view(),
        name="project-timeline",
    ),
    # M8.B1: effort stime & consuntivo
    path(
        "projects/<uuid:project_id>/effort",
        effort_views.ProjectEffortView.as_view(),
        name="project-effort",
    ),
    path(
        "effort/team",
        effort_views.TeamEffortView.as_view(),
        name="effort-team",
    ),
    path("system/status", system_views.SystemStatusView.as_view(), name="system-status"),
    path("system/backups", system_views.BackupListView.as_view(), name="system-backups"),
    path(
        "system/backups/<str:backup_id>/verify",
        system_views.BackupVerifyView.as_view(),
        name="system-backup-verify",
    ),
    path(
        "system/backups/<str:backup_id>/restore-plan",
        system_views.BackupRestorePlanView.as_view(),
        name="system-backup-restore-plan",
    ),
    path(
        "system/purge-projects",
        system_views.PurgeProjectsView.as_view(),
        name="system-purge-projects",
    ),
    path("schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("", include(router.urls)),
]
