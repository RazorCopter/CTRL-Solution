import { useDialogFocusReturn } from "@/lib/useDialogFocusReturn";
import * as Dialog from "@radix-ui/react-dialog";
import { Command } from "cmdk";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { useSession } from "@/features/auth/session";
import type { ProjectRow } from "@/features/projects/types";
import {
  canAdminister,
  canCreateProjects,
  canGenerateReports,
  canRunImports,
} from "@/lib/permissions";
import { useList } from "@/lib/useList";

const ACTIONS = [
  { to: "/", label: "nav.dashboard" },
  { to: "/intake", label: "nav.intake" },
  { to: "/progetti", label: "nav.projects" },
  { to: "/progetti/nuovo", label: "nav.newProject", requires: "create" },
  { to: "/debiti", label: "nav.governance" },
  { to: "/effort", label: "nav.effort" },
  { to: "/report", label: "nav.reports", requires: "reports" },
  { to: "/catalogo", label: "nav.catalog" },
  { to: "/anagrafiche", label: "nav.registry" },
  { to: "/import", label: "nav.import", requires: "imports" },
  { to: "/audit", label: "nav.audit", requires: "audit" },
  { to: "/amministrazione", label: "nav.admin", requires: "admin" },
] as const;

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** Palette Ctrl+K: in M1 solo navigazione (la ricerca di progetti/controlli arriva con M2). */
export function CommandPalette({ open, onOpenChange }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { session } = useSession();
  const dialogFocus = useDialogFocusReturn();
  const [search, setSearch] = useState("");
  const projects = useList<ProjectRow>("projects", "/projects", open);
  const select = (to: string) => {
    navigate(to);
    onOpenChange(false);
    setSearch("");
  };
  const allowed = ACTIONS.filter(
    (action) =>
      !("requires" in action) ||
      (action.requires === "admin"
        ? canAdminister(session)
        : action.requires === "audit"
          ? Boolean(session?.is_admin)
          : action.requires === "create"
            ? canCreateProjects(session)
            : action.requires === "reports"
              ? canGenerateReports(session)
              : canRunImports(session)),
  );
  const needle = search.trim().toLocaleLowerCase("it");
  const items = allowed.filter((action) =>
    t(action.label).toLocaleLowerCase("it").includes(needle),
  );
  const matchedProjects = (projects.data ?? [])
    .filter(
      (p) =>
        !needle ||
        `${p.code} ${p.name} ${p.change_office_name ?? ""} ${p.pm_name ?? ""}`
          .toLocaleLowerCase("it")
          .includes(needle),
    )
    .slice(0, needle ? 8 : 5);
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 animate-fade-in bg-black/40" />
        <Dialog.Content
          {...dialogFocus}
          className="fixed left-1/2 top-24 z-50 w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 animate-slide-up overflow-hidden rounded-lg border border-border bg-card shadow-raised"
        >
          <Dialog.Title className="sr-only">{t("app.commandPalette")}</Dialog.Title>
          <Dialog.Description className="sr-only">
            Cerca una voce e premi Invio per aprirla. Escape chiude la ricerca.
          </Dialog.Description>
          <Command label={t("app.commandPalette")} shouldFilter={false}>
            <Command.Input
              autoFocus
              value={search}
              onValueChange={setSearch}
              placeholder={t("app.commandPalette")}
              className="h-12 w-full border-b border-border bg-transparent px-4 text-sm outline-none"
            />
            <Command.List className="max-h-80 overflow-y-auto p-2">
              <Command.Empty className="p-4 text-center text-sm text-muted-foreground">
                {t("app.empty")}
              </Command.Empty>
              {items.length > 0 && (
                <Command.Group heading="Navigazione" className="text-xs text-muted-foreground">
                  {items.map((action) => (
                    <Command.Item
                      key={action.to}
                      value={action.to}
                      onSelect={() => select(action.to)}
                      className="cursor-pointer rounded-md px-3 py-2 text-sm text-foreground aria-selected:bg-muted"
                    >
                      {t(action.label)}
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
              {matchedProjects.length > 0 && (
                <Command.Group heading="Progetti" className="mt-2 text-xs text-muted-foreground">
                  {matchedProjects.map((p) => (
                    <Command.Item
                      key={p.id}
                      value={`project-${p.id}`}
                      onSelect={() => select(`/progetti/${p.id}`)}
                      className="flex cursor-pointer items-center justify-between gap-3 rounded-md px-3 py-2 text-sm text-foreground aria-selected:bg-muted"
                    >
                      <span className="min-w-0 truncate">
                        <span className="mr-2 font-mono text-xs text-accent">{p.code}</span>
                        {p.name}
                      </span>
                      {p.change_office_name && (
                        <span className="shrink-0 text-xs text-muted-foreground">
                          {p.change_office_name}
                        </span>
                      )}
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
