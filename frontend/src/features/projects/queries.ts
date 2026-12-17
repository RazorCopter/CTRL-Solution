import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, api } from "@/lib/api";
import { useList } from "@/lib/useList";

import type {
  AdrRow,
  ApplicationCI,
  Architect,
  CatalogVersionRef,
  DerogationRow,
  IntegrationRow,
  MatrixData,
  MeetingMinuteRow,
  Office,
  PersonRef,
  ProjectDetail,
  ProjectLifecycleDetail,
  ProjectStakeholderRow,
  RaidItemRow,
  SessionDetail,
  SessionSummary,
  SolutionDesignRow,
  SupplierRef,
  TimelineEventRow,
} from "./types";

export function useProject(projectId: string | undefined) {
  return useQuery({
    queryKey: ["project", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<ProjectDetail>(`/projects/${projectId}`),
  });
}

export function useProjectSessions(projectId: string | undefined) {
  return useQuery({
    queryKey: ["project-sessions", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<SessionSummary[]>(`/projects/${projectId}/sessions`),
  });
}

export function useMatrix(projectId: string | undefined) {
  return useQuery({
    queryKey: ["project-matrix", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<MatrixData>(`/projects/${projectId}/matrix`),
  });
}

export function useSessionDetail(sessionId: string | undefined) {
  return useQuery({
    queryKey: ["session", sessionId],
    enabled: Boolean(sessionId),
    queryFn: () => api.get<SessionDetail>(`/sessions/${sessionId}`),
  });
}

export const useOffices = () => useList<Office>("offices", "/registry/offices?active=true");
export const usePersons = () => useList<PersonRef>("persons", "/registry/persons?active=true");
export const useSuppliers = () =>
  useList<SupplierRef>("suppliers", "/registry/suppliers?active=true");
export const useArchitects = () => useList<Architect>("architects", "/registry/architects");
export const useCatalogVersions = () =>
  useList<CatalogVersionRef>("catalog", "/catalog/versions?status=PUBLISHED");
export const useApplicationCIs = () =>
  useList<ApplicationCI>("applications", "/registry/applications?active=true");

export function useProjectLifecycle(projectId: string | undefined) {
  return useQuery({
    queryKey: ["project-lifecycle", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<ProjectLifecycleDetail>(`/projects/${projectId}/lifecycle`),
  });
}

export function useProjectStakeholders(projectId: string | undefined) {
  return useQuery({
    queryKey: ["project-stakeholders", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<ProjectStakeholderRow[]>(`/projects/${projectId}/stakeholders`),
  });
}

export const useProjectDesigns = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-designs", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<SolutionDesignRow[]>(`/projects/${projectId}/designs`),
  });

export const useProjectAdrs = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-adrs", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<AdrRow[]>(`/projects/${projectId}/adrs`),
  });

export const useProjectIntegrations = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-integrations", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<IntegrationRow[]>(`/projects/${projectId}/integrations`),
  });

export const useProjectDerogations = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-derogations", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<DerogationRow[]>(`/projects/${projectId}/derogations`),
  });

export const useProjectRaid = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-raid", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<RaidItemRow[]>(`/projects/${projectId}/raid`),
  });

export const useProjectMinutes = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-minutes", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api.get<MeetingMinuteRow[]>(`/projects/${projectId}/minutes`),
  });

export const useProjectTimeline = (projectId: string | undefined) =>
  useQuery({
    queryKey: ["project-timeline", projectId],
    enabled: Boolean(projectId),
    queryFn: () =>
      api.get<{ project_id: string; events: TimelineEventRow[] }>(
        `/projects/${projectId}/timeline`,
      ),
  });

/** Dopo una scrittura si ricaricano progetto, sessioni, matrice ed elenco progetti. */
export function useRefreshProject() {
  const queryClient = useQueryClient();
  return async () => {
    await Promise.all(
      [
        "projects",
        "project",
        "project-sessions",
        "project-matrix",
        "project-lifecycle",
        "project-stakeholders",
        "project-designs",
        "project-adrs",
        "project-integrations",
        "project-derogations",
        "project-raid",
        "project-minutes",
        "project-timeline",
        "debts",
        "schedule",
        "intake",
        "session",
      ].map((key) => queryClient.invalidateQueries({ queryKey: [key] })),
    );
  };
}

/** Messaggio leggibile da un errore API (problem+json) o di rete. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.problem.detail || error.problem.title;
  return "Operazione non riuscita. Riprova tra poco.";
}
