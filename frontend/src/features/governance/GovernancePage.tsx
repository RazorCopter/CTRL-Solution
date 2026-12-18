import * as Tabs from "@radix-ui/react-tabs";
import { useSearchParams } from "react-router-dom";

import { PageHeader } from "@/components/PageHeader";
import { useSession } from "@/features/auth/session";
import { CAPABILITIES, hasCapability } from "@/lib/permissions";

import { tabClass } from "./tabClass";
import { BoardPanel, DebtsPanel, SchedulePanel } from "./GovernancePanels";
import { RedmineDebtSyncPanel } from "./RedmineDebtSyncPanel";

const TABS = [
  { value: "scadenzario", label: "Scadenzario" },
  { value: "debiti", label: "Debiti tecnici" },
  { value: "board", label: "Decisioni Board" },
  { value: "redmine", label: "Quadratura Redmine" },
] as const;

/** Registro trasversale: scadenzario dei rientri, debiti tecnici, escalation Board (R4). */
export function GovernancePage() {
  const { session } = useSession();
  const [search, setSearch] = useSearchParams();
  const requested = search.get("tab");
  const tab = TABS.some((t) => t.value === requested) ? (requested as string) : "scadenzario";
  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Controlli"
        title="Debiti & Board"
        description="Rientri dei debiti tecnici e decisioni del Board sui controlli bloccanti non conformi (regola R4)."
      />
      <Tabs.Root
        value={tab}
        onValueChange={(value) => setSearch({ tab: value }, { replace: true })}
      >
        <Tabs.List
          aria-label="Sezioni"
          className="mb-6 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-border"
        >
          {TABS.map((t) => (
            <Tabs.Trigger key={t.value} value={t.value} className={tabClass}>
              {t.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="scadenzario" className="focus-visible:outline-none">
          <SchedulePanel />
        </Tabs.Content>
        <Tabs.Content value="debiti" className="focus-visible:outline-none">
          <DebtsPanel canManage={hasCapability(session, CAPABILITIES.MANAGE_DEBTS)} />
        </Tabs.Content>
        <Tabs.Content value="board" className="focus-visible:outline-none">
          <BoardPanel canDecide={hasCapability(session, CAPABILITIES.DECIDE_BOARD)} />
        </Tabs.Content>
        <Tabs.Content value="redmine" className="focus-visible:outline-none">
          <RedmineDebtSyncPanel canManage={hasCapability(session, CAPABILITIES.MANAGE_DEBTS)} />
        </Tabs.Content>
      </Tabs.Root>
    </section>
  );
}
