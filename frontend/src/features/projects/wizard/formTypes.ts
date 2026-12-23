import type { DistintaCIInput, ProjectDetail, ProjectLink } from "../types";

export interface ControlChoice {
  applicable: boolean;
  na_reason: string;
}

/** Valori del form di censimento (e, per i primi tre passi, della modifica progetto). */
export interface ProjectFormValues {
  // 1 · anagrafica
  name: string;
  description: string;
  type: string;
  demand_id: string;
  distinta_sd_id: number | null;
  distinta_sd_url: string;
  redmine_project_id: string;
  distinta_cis: DistintaCIInput[];
  links: ProjectLink[];
  // 2 · organizzazione
  change_office: string;
  pm: string;
  owner: string;
  co_architects: string[];
  suppliers: string[];
  // 3 · pianificazione
  start_date: string;
  golive_planned_date: string;
  end_planned_date: string;
  first_verification_date: string;
  // 4 · catalogo e applicabilità
  catalog_version: string;
  controls: Record<string, ControlChoice>;
}

export const EMPTY_VALUES: ProjectFormValues = {
  name: "",
  description: "",
  type: "",
  demand_id: "",
  distinta_sd_id: null,
  distinta_sd_url: "",
  redmine_project_id: "",
  distinta_cis: [],
  links: [],
  change_office: "",
  pm: "",
  owner: "",
  co_architects: [],
  suppliers: [],
  start_date: "",
  golive_planned_date: "",
  end_planned_date: "",
  first_verification_date: "",
  catalog_version: "",
  controls: {},
};

export function valuesFromProject(project: ProjectDetail): ProjectFormValues {
  return {
    ...EMPTY_VALUES,
    name: project.name,
    description: project.description,
    type: project.type,
    demand_id: project.demand_id,
    distinta_sd_id: project.distinta_sd_id ?? null,
    distinta_sd_url: project.distinta_sd_url ?? "",
    redmine_project_id: project.redmine_project_id ?? "",
    distinta_cis: [],
    links: project.links.map(({ kind, label, url }) => ({ kind, label, url })),
    change_office: project.change_office ?? "",
    pm: project.pm ?? "",
    owner: project.owner === null ? "" : String(project.owner),
    co_architects: project.co_architects.map((u) => String(u.id)),
    suppliers: project.suppliers.map((s) => s.id),
    start_date: project.start_date ?? "",
    golive_planned_date: project.golive_planned_date ?? "",
    end_planned_date: project.end_planned_date ?? "",
  };
}

/** Campi di ciascun passo, per la validazione per-passo. */
export const STEP_FIELDS: Record<string, (keyof ProjectFormValues)[]> = {
  anagrafica: ["name", "description", "type", "demand_id", "links"],
  organizzazione: ["change_office", "pm", "owner", "co_architects", "suppliers"],
  pianificazione: [
    "start_date",
    "golive_planned_date",
    "end_planned_date",
    "first_verification_date",
  ],
  catalogo: ["catalog_version", "controls"],
};

const empty = <T>(value: T | "") => (value === "" ? null : value);

/** Dati comuni a creazione e modifica, nel formato dell'API. */
export function commonPayload(values: ProjectFormValues) {
  return {
    name: values.name.trim(),
    description: values.description.trim(),
    type: values.type,
    demand_id: values.demand_id.trim(),
    distinta_sd_id: values.distinta_sd_id,
    distinta_sd_url: values.distinta_sd_url.trim(),
    redmine_project_id: values.redmine_project_id.trim(),
    ...(values.distinta_cis.length > 0 ? { distinta_cis: values.distinta_cis } : {}),
    links: values.links
      .filter((link) => link.url.trim())
      .map((link) => ({
        kind: link.kind,
        label: link.label.trim() || link.url,
        url: link.url.trim(),
      })),
    change_office: values.change_office,
    pm: empty(values.pm),
    co_architects: values.co_architects.map(Number),
    suppliers: values.suppliers,
    start_date: empty(values.start_date),
    golive_planned_date: empty(values.golive_planned_date),
    end_planned_date: empty(values.end_planned_date),
  };
}

/** Controlli NA senza motivazione, per bloccare il passo (R7). */
export function missingReasons(values: ProjectFormValues): string[] {
  return Object.entries(values.controls)
    .filter(([, c]) => !c.applicable && !c.na_reason.trim())
    .map(([id]) => id);
}
