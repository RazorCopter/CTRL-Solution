export interface Debt {
  id: string;
  project: string;
  project_code: string;
  project_name: string;
  origin_kind?: "CONTROL" | "ADR" | "DEROGATION" | "MANUAL";
  origin_label?: string;
  control_code: string | null;
  severity?: string;
  category?: string;
  remediation_plan?: string;
  external_id: string;
  description: string;
  owner: string | null;
  owner_name: string | null;
  due_date: string | null;
  status: "APERTO" | "CHIUSO";
  closed_at: string | null;
  overdue: boolean;
  days_to_due: number | null;
  bucket: string;
  version: number;
}

export interface BoardItem {
  id: string;
  project: string;
  project_code: string;
  project_name: string;
  control_code: string;
  status: "IN_ATTESA" | "APPROVATA_DEROGA" | "RESPINTA";
  decision_date: string | null;
  reference: string;
  notes: string;
  decided_by_name: string | null;
  version: number;
}

export interface ScheduleRow {
  kind: "DEBITO" | "RIENTRO";
  id: string;
  project: string;
  project_code: string;
  project_name: string;
  origin_kind?: "CONTROL" | "ADR" | "DEROGATION" | "MANUAL";
  origin_label?: string;
  control_code: string | null;
  severity?: string;
  category?: string;
  remediation_plan?: string;
  external_id: string;
  owner_name: string | null;
  due_date: string | null;
  bucket: "SCADUTI" | "ENTRO_30_GIORNI" | "OLTRE" | "SENZA_SCADENZA";
  days_to_due: number | null;
}

export interface ScheduleData {
  rows: ScheduleRow[];
  buckets: Record<string, number>;
}

export const BUCKET_LABEL: Record<ScheduleRow["bucket"], string> = {
  SCADUTI: "Scaduti",
  ENTRO_30_GIORNI: "Entro 30 giorni",
  OLTRE: "Oltre 30 giorni",
  SENZA_SCADENZA: "Senza scadenza",
};

export const BOARD_LABEL: Record<BoardItem["status"], string> = {
  IN_ATTESA: "In attesa",
  APPROVATA_DEROGA: "Deroga approvata",
  RESPINTA: "Respinta",
};
