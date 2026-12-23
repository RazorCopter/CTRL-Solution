/**
 * Paginazione completa delle issue Redmine tramite il bridge (M12 · Task 5b).
 *
 * Il bridge restituisce una pagina per chiamata (`limit`/`offset`): per confrontare tutto il
 * perimetro si itera finché `offset < total_count`, con un tetto di sicurezza (default 2000 issue).
 * Sola lettura: nessuna scrittura verso Redmine.
 */

import { fetchRedmineIssues, type RedmineIssue, type RedmineIssuesResult } from "./redmineBridge";

export const REDMINE_PAGE_SIZE = 100;
export const REDMINE_MAX_ISSUES = 2000;

export type RedmineIssuesQuery = Parameters<typeof fetchRedmineIssues>[0];

export interface FetchAllRedmineResult {
  issues: RedmineIssue[];
  /** `total_count` dichiarato da Redmine. */
  totalCount: number;
  /** `true` se sono state lette tutte le issue (nessun tetto raggiunto, nessuna pagina mancante). */
  complete: boolean;
  /** `true` se il caricamento si è fermato per il tetto di sicurezza. */
  capped: boolean;
}

export interface FetchAllOptions {
  pageSize?: number;
  maxIssues?: number;
  /** Iniettabile nei test; di default usa il bridge. */
  fetchPage?: (params: NonNullable<RedmineIssuesQuery>) => Promise<RedmineIssuesResult>;
}

export async function fetchAllRedmineIssues(
  query: Omit<NonNullable<RedmineIssuesQuery>, "limit" | "offset">,
  options: FetchAllOptions = {},
): Promise<FetchAllRedmineResult> {
  const pageSize = options.pageSize ?? REDMINE_PAGE_SIZE;
  const maxIssues = options.maxIssues ?? REDMINE_MAX_ISSUES;
  const fetchPage = options.fetchPage ?? fetchRedmineIssues;

  const byId = new Map<number, RedmineIssue>();
  let offset = 0;
  let totalCount = 0;
  let complete = false;
  let capped = false;

  for (;;) {
    // Ordinamento stabile per id: evita salti/duplicati se i ticket cambiano durante la lettura.
    const page = await fetchPage({ sort: "id:asc", ...query, limit: pageSize, offset });
    totalCount = page.total_count;
    for (const issue of page.issues) byId.set(issue.id, issue);

    if (page.issues.length === 0) {
      complete = offset >= totalCount;
      break;
    }
    offset += page.issues.length;
    if (offset >= totalCount) {
      complete = true;
      break;
    }
    if (offset >= maxIssues) {
      capped = true;
      break;
    }
  }

  return { issues: Array.from(byId.values()), totalCount, complete, capped };
}
