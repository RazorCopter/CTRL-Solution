/* eslint-disable @typescript-eslint/require-await -- mock asincroni del bridge */
import { describe, expect, it, vi } from "vitest";

import type { RedmineIssue, RedmineIssuesResult } from "./redmineBridge";
import { fetchAllRedmineIssues } from "./redmineIssuesPaging";

function makeIssues(from: number, count: number): RedmineIssue[] {
  return Array.from({ length: count }, (_, i) => ({ id: from + i, subject: `T${from + i}` }));
}

/** Bridge simulato con `total` issue: restituisce la pagina richiesta (limit/offset). */
function fakeBridge(total: number) {
  return vi.fn(async (p: { limit?: number; offset?: number }): Promise<RedmineIssuesResult> => {
    const offset = p.offset ?? 0;
    const limit = p.limit ?? 25;
    const count = Math.max(0, Math.min(limit, total - offset));
    return {
      ok: true,
      url: "x",
      total_count: total,
      offset,
      limit,
      issues: makeIssues(offset + 1, count),
    };
  });
}

describe("fetchAllRedmineIssues", () => {
  it("una sola pagina se total_count <= 100", async () => {
    const fetchPage = fakeBridge(40);
    const res = await fetchAllRedmineIssues({ project_id: "p" }, { fetchPage });
    expect(fetchPage).toHaveBeenCalledTimes(1);
    expect(res.issues).toHaveLength(40);
    expect(res.complete).toBe(true);
    expect(res.capped).toBe(false);
  });

  it("con >100 issue itera gli offset a passi di 100 e le legge tutte", async () => {
    const fetchPage = fakeBridge(250);
    const res = await fetchAllRedmineIssues(
      { project_id: "p", tracker_id: "7", status_id: "*" },
      { fetchPage },
    );
    expect(fetchPage.mock.calls.map(([p]) => p.offset)).toEqual([0, 100, 200]);
    expect(fetchPage.mock.calls.every(([p]) => p.limit === 100)).toBe(true);
    expect(fetchPage.mock.calls[0]![0]).toMatchObject({
      project_id: "p",
      tracker_id: "7",
      status_id: "*",
    });
    expect(res.issues).toHaveLength(250);
    expect(res.totalCount).toBe(250);
    expect(new Set(res.issues.map((i) => i.id)).size).toBe(250);
    expect(res.complete).toBe(true);
  });

  it("multiplo esatto di 100: nessuna pagina in più", async () => {
    const fetchPage = fakeBridge(200);
    const res = await fetchAllRedmineIssues({}, { fetchPage });
    expect(fetchPage).toHaveBeenCalledTimes(2);
    expect(res.issues).toHaveLength(200);
  });

  it("si ferma al tetto di sicurezza e segnala il caricamento incompleto", async () => {
    const fetchPage = fakeBridge(5000);
    const res = await fetchAllRedmineIssues({}, { fetchPage, maxIssues: 300 });
    expect(fetchPage).toHaveBeenCalledTimes(3);
    expect(res.issues).toHaveLength(300);
    expect(res.totalCount).toBe(5000);
    expect(res.complete).toBe(false);
    expect(res.capped).toBe(true);
  });

  it("tetto di default 2000", async () => {
    const fetchPage = fakeBridge(2500);
    const res = await fetchAllRedmineIssues({}, { fetchPage });
    expect(res.issues).toHaveLength(2000);
    expect(res.capped).toBe(true);
    expect(res.complete).toBe(false);
  });

  it("una pagina vuota anticipata non causa cicli infiniti", async () => {
    const fetchPage = vi.fn(
      async (p: { offset?: number }): Promise<RedmineIssuesResult> => ({
        ok: true,
        url: "x",
        total_count: 500,
        offset: p.offset ?? 0,
        limit: 100,
        issues: (p.offset ?? 0) === 0 ? makeIssues(1, 100) : [],
      }),
    );
    const res = await fetchAllRedmineIssues({}, { fetchPage });
    expect(fetchPage).toHaveBeenCalledTimes(2);
    expect(res.issues).toHaveLength(100);
    expect(res.complete).toBe(false);
  });

  it("deduplica le issue ripetute tra pagine", async () => {
    const pages = [makeIssues(1, 100), makeIssues(100, 50)]; // id 100 duplicato
    const fetchPage = vi.fn(
      async (p: { offset?: number }): Promise<RedmineIssuesResult> => ({
        ok: true,
        url: "x",
        total_count: 150,
        offset: p.offset ?? 0,
        limit: 100,
        issues: pages[(p.offset ?? 0) === 0 ? 0 : 1]!,
      }),
    );
    const res = await fetchAllRedmineIssues({}, { fetchPage });
    expect(res.issues).toHaveLength(149);
  });

  it("propaga l'errore del bridge senza risultati parziali", async () => {
    const fetchPage = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        url: "x",
        total_count: 300,
        offset: 0,
        limit: 100,
        issues: makeIssues(1, 100),
      })
      .mockRejectedValueOnce(new Error("timeout"));
    await expect(fetchAllRedmineIssues({}, { fetchPage })).rejects.toThrow("timeout");
  });
});
