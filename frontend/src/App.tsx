import { Suspense, lazy, useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { AppShell } from "@/components/AppShell";
import { CommandPalette } from "@/components/CommandPalette";
import { LoadingState } from "@/components/UiState";
import { LoginPage } from "@/features/auth/LoginPage";
import { SessionExpiredDialog } from "@/features/auth/SessionExpiredDialog";
import { useSession } from "@/features/auth/session";
import {
  canAdminister,
  canCreateProjects,
  canGenerateReports,
  canRunImports,
} from "@/lib/permissions";

const HomePage = lazy(() =>
  import("@/features/dashboard/HomePage").then((m) => ({ default: m.HomePage })),
);
const IntakePage = lazy(() =>
  import("@/features/intake/IntakePage").then((m) => ({ default: m.IntakePage })),
);
const ProjectsPage = lazy(() =>
  import("@/features/projects/ProjectsPage").then((m) => ({ default: m.ProjectsPage })),
);
const ProjectWizardPage = lazy(() =>
  import("@/features/projects/wizard/ProjectWizardPage").then((m) => ({
    default: m.ProjectWizardPage,
  })),
);
const ProjectDetailPage = lazy(() =>
  import("@/features/projects/ProjectDetailPage").then((m) => ({ default: m.ProjectDetailPage })),
);
const EditProjectPage = lazy(() =>
  import("@/features/projects/EditProjectPage").then((m) => ({ default: m.EditProjectPage })),
);
const SessionPage = lazy(() =>
  import("@/features/projects/SessionPage").then((m) => ({ default: m.SessionPage })),
);
const GovernancePage = lazy(() =>
  import("@/features/governance/GovernancePage").then((m) => ({ default: m.GovernancePage })),
);
const EffortPage = lazy(() =>
  import("@/features/effort/EffortPage").then((m) => ({ default: m.EffortPage })),
);
const ReportsPage = lazy(() =>
  import("@/features/reports/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const CatalogPage = lazy(() =>
  import("@/features/catalog/CatalogPage").then((m) => ({ default: m.CatalogPage })),
);
const RegistryPage = lazy(() =>
  import("@/features/registry/RegistryPage").then((m) => ({ default: m.RegistryPage })),
);
const ImportPage = lazy(() =>
  import("@/features/imports/ImportPage").then((m) => ({ default: m.ImportPage })),
);
const AuditPage = lazy(() =>
  import("@/features/admin/AuditPage").then((m) => ({ default: m.AuditPage })),
);
const AdminPage = lazy(() =>
  import("@/features/admin/AdminPage").then((m) => ({ default: m.AdminPage })),
);
const PersonalSettingsPage = lazy(() =>
  import("@/features/settings/PersonalSettingsPage").then((m) => ({
    default: m.PersonalSettingsPage,
  })),
);

export default function App() {
  const { status, session } = useSession();
  const { t } = useTranslation();
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  if (status === "loading") {
    return (
      <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
        {t("app.loading")}
      </div>
    );
  }

  if (status === "anonymous") {
    return <LoginPage />;
  }

  return (
    <>
      <Suspense fallback={<LoadingState rows={8} />}>
        <Routes>
          <Route element={<AppShell onOpenCommandPalette={() => setPaletteOpen(true)} />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/intake" element={<IntakePage />} />
            <Route path="/progetti" element={<ProjectsPage />} />
            <Route
              path="/progetti/nuovo"
              element={
                canCreateProjects(session) ? (
                  <ProjectWizardPage />
                ) : (
                  <Navigate to="/progetti" replace />
                )
              }
            />
            <Route path="/progetti/:projectId" element={<ProjectDetailPage />} />
            <Route path="/progetti/:projectId/modifica" element={<EditProjectPage />} />
            <Route path="/progetti/:projectId/sessioni/:sessionId" element={<SessionPage />} />
            <Route path="/debiti" element={<GovernancePage />} />
            <Route path="/effort" element={<EffortPage />} />
            <Route path="/impostazioni" element={<PersonalSettingsPage />} />
            <Route
              path="/report"
              element={canGenerateReports(session) ? <ReportsPage /> : <Navigate to="/" replace />}
            />
            <Route path="/catalogo" element={<CatalogPage />} />
            <Route path="/anagrafiche" element={<RegistryPage />} />
            <Route
              path="/import"
              element={canRunImports(session) ? <ImportPage /> : <Navigate to="/" replace />}
            />
            <Route
              path="/audit"
              element={session?.is_admin ? <AuditPage /> : <Navigate to="/" replace />}
            />
            <Route
              path="/amministrazione"
              element={canAdminister(session) ? <AdminPage /> : <Navigate to="/" replace />}
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </Suspense>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <SessionExpiredDialog />
    </>
  );
}
