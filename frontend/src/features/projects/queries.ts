import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, api } from "@/lib/api";
import { useList } from "@/lib/useList";

import type {
  ApplicationCI,
  Architect,
  CatalogVersionRef,
  MatrixData,
  Office,
  PersonRef,
  ProjectDetail,
  ProjectLifecycleDetail,
  ProjectStakeholderRow,
  SessionDetail,
  SessionSummary,
  SupplierRef,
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
