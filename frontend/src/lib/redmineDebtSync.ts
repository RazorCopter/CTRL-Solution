/**
 * Logica pura della quadratura debiti tecnici CTRL <-> Redmine (M12 · Task 5).
 *
 * Redmine è il master del dato: CTRL si allinea a Redmine, mai il contrario (nessuna scrittura
 * verso Redmine). Questo modulo non ha effetti collaterali ed è coperto da test Vitest.
 */

import type { Debt } from "@/features/governance/types";

import { formatDate } from "./dates";
import { getCustomField, normalizeRedmineId, type RedmineIssue } from "./redmineBridge";

export type DebtSeverity = "CRITICA" | "ALTA" | "MEDIA" | "BASSA";

/** Severità Redmine; `null` se Redmine non fornisce alcuna indicazione (indice e priorità vuoti). */
export function mapSeverityStrict(issue: RedmineIssue): DebtSeverity | null {
  const raw = (
    getCustomField(issue, "Indice di Valutazione", "Priorità - Debito tecnico") ||
    issue.priority?.name ||
    ""
  ).toLowerCase();
  if (!raw) return null;
  if (raw.includes("critic") || raw.includes("immediat")) return "CRITICA";
  if (raw.includes("alt") || raw.includes("urg")) return "ALTA";
  if (raw.includes("bass") || raw.includes("non alta")) return "BASSA";
  return "MEDIA";
}

export function mapSeverity(issue: RedmineIssue): DebtSeverity {
  return mapSeverityStrict(issue) ?? "MEDIA";
}

/** Categoria CTRL dal custom field Redmine; stringa vuota se assente o non riconosciuta. */
export function mapCategory(issue: RedmineIssue): string {
  const cat = getCustomField(
    issue,
    "Categoria Debito",
    "Categoria e Tipologia Debito",
  ).toLowerCase();
  if (cat.includes("doc")) return "DOCUMENTALE";
  if (cat.includes("sicur") || cat.includes("sec")) return "SICUREZZA";
  if (cat.includes("dat")) return "DATI";
  if (cat.includes("integ")) return "INTEGRAZIONE";
  if (cat.includes("oper") || cat.includes("perf") || cat.includes("resil")) return "OPERATIVO";
  if (cat.includes("arch")) return "ARCHITETTURALE";
  return "";
}

export function isRedmineClosed(issue: RedmineIssue): boolean {
  const s = (issue.status?.name || "").toLowerCase();
  return (
    s.includes("chius") || s.includes("closed") || s.includes("risolt") || Boolean(issue.closed_on)
  );
}

/** Converte eventuale data italiana dd/mm/yyyy o ISO yyyy-mm-dd in yyyy-mm-dd. */
export function parseRedmineDate(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const s = raw.trim();
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
  const m = s.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (m) return `${m[3]}-${m[2]}-${m[1]}`;
  return null;
}

/** Scadenza del debito su Redmine: custom field «Chiusura prevista Remediation», altrimenti `due_date`. */
export function getRedmineDueDate(issue: RedmineIssue): string | null {
  return (
    parseRedmineDate(getCustomField(issue, "Chiusura prevista Remediation")) ||
    parseRedmineDate(issue.due_date)
  );
}

/** Motivo per cui l'issue non si può importare (scadenza assente su Redmine), altrimenti `null`. */
export function importBlockReason(issue: RedmineIssue): string | null {
  if (!getRedmineDueDate(issue)) {
    return `Il ticket #${issue.id} non ha una scadenza su Redmine: imposta «Chiusura prevista Remediation» (o la data di scadenza) su Redmine prima di importarlo.`;
  }
  return null;
}

/** URL per aprire (solo lettura/navigazione) la creazione di una nuova issue su Redmine. */
export function buildRedmineNewIssueUrl(
  baseUrl: string,
  project: string,
  trackerId?: string,
): string {
  const base = baseUrl.replace(/\/+$/, "");
  const url = `${base}/projects/${encodeURIComponent(project)}/issues/new`;
  return trackerId ? `${url}?issue[tracker_id]=${encodeURIComponent(trackerId)}` : url;
}

// ── Riconciliazione ────────────────────────────────────────────────────────

/** Valori CTRL da riallineare a Redmine per un debito disallineato. */
export interface AlignmentPlan {
  /** Campi da inviare in PATCH (con `source="REDMINE"`). Vuoto se non c'è nulla da aggiornare. */
  patch: { due_date?: string; severity?: DebtSeverity; category?: string };
  /** Redmine è chiuso e il debito CTRL è aperto: chiudere via `debts/:id/close`. */
  close: boolean;
  /** Redmine riaperto ma debito CTRL chiuso: NON si riapre (D4), solo avviso. */
  reopenBlocked: boolean;
}

export interface MismatchRow {
  issue: RedmineIssue;
  debt: Debt;
  reasons: string[];
  plan: AlignmentPlan;
}

export interface MatchedRow {
  issue: RedmineIssue;
  debt: Debt;
}

export interface Reconciliation {
  onlyRedmine: RedmineIssue[];
  mismatched: MismatchRow[];
  matched: MatchedRow[];
  /** Debiti CTRL aperti senza controparte tra le issue lette. */
  onlyCtrl: Debt[];
}

export function closeNote(issue: RedmineIssue): string {
  return `Chiuso su Redmine #${issue.id}`;
}

export function planIsEmpty(plan: AlignmentPlan): boolean {
  return Object.keys(plan.patch).length === 0 && !plan.close;
}

/** Cosa fare per riallineare un debito CTRL alla issue Redmine (Redmine master). */
export function buildAlignmentPlan(issue: RedmineIssue, debt: Debt): AlignmentPlan {
  const rmClosed = isRedmineClosed(issue);
  const ctrlClosed = debt.status === "CHIUSO";
  if (ctrlClosed) {
    // Un debito chiuso non si modifica; se Redmine è aperto non lo riapriamo (D4).
    return { patch: {}, close: false, reopenBlocked: !rmClosed };
  }
  if (rmClosed) {
    return { patch: {}, close: true, reopenBlocked: false };
  }
  const patch: AlignmentPlan["patch"] = {};
  const rmDue = getRedmineDueDate(issue);
  if (rmDue && rmDue !== debt.due_date) patch.due_date = rmDue;
  const severity = mapSeverityStrict(issue);
  if (severity && severity !== debt.severity) patch.severity = severity;
  const category = mapCategory(issue);
  if (category && category !== debt.category) patch.category = category;
  return { patch, close: false, reopenBlocked: false };
}

function mismatchReasons(issue: RedmineIssue, debt: Debt): string[] {
  const reasons: string[] = [];
  const rmClosed = isRedmineClosed(issue);
  const ctrlClosed = debt.status === "CHIUSO";
  if (rmClosed !== ctrlClosed) {
    reasons.push(`Stato diverso (Redmine: ${issue.status?.name || "–"} vs CTRL: ${debt.status})`);
  }
  // La scadenza di un debito chiuso non è più modificabile: non genera disallineamento.
  const rmDue = getRedmineDueDate(issue);
  if (!ctrlClosed && rmDue && debt.due_date && rmDue !== debt.due_date) {
    reasons.push(
      `Scadenza diversa (Redmine: ${formatDate(rmDue)} vs CTRL: ${formatDate(debt.due_date)})`,
    );
  }
  return reasons;
}

/** Confronta le issue Redmine con i debiti CTRL (abbinamento per `external_id` <-> `#id`). */
export function computeReconciliation(issues: RedmineIssue[], debts: Debt[]): Reconciliation {
  const debtByExtId = new Map<string, Debt>();
  for (const d of debts) {
    const norm = normalizeRedmineId(d.external_id);
    if (norm) debtByExtId.set(norm, d);
  }

  const seenCtrlIds = new Set<string>();
  const onlyRedmine: RedmineIssue[] = [];
  const mismatched: MismatchRow[] = [];
  const matched: MatchedRow[] = [];

  for (const issue of issues) {
    const debt = debtByExtId.get(normalizeRedmineId(issue.id));
    if (!debt) {
      onlyRedmine.push(issue);
      continue;
    }
    seenCtrlIds.add(debt.id);
    const reasons = mismatchReasons(issue, debt);
    if (reasons.length > 0) {
      mismatched.push({ issue, debt, reasons, plan: buildAlignmentPlan(issue, debt) });
    } else {
      matched.push({ issue, debt });
    }
  }

  const onlyCtrl = debts.filter((d) => d.status === "APERTO" && !seenCtrlIds.has(d.id));
  return { onlyRedmine, mismatched, matched, onlyCtrl };
}

/**
 * Il bucket «Solo in CTRL» è affidabile solo se sono state lette TUTTE le issue e senza filtro di
 * stato (con «Solo aperti» un debito il cui ticket è chiuso su Redmine risulterebbe «assente»).
 */
export function isOnlyCtrlReliable(opts: { complete: boolean; statusFilter: string }): boolean {
  return opts.complete && opts.statusFilter === "*";
}
