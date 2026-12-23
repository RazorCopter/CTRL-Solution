import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Loader2, Rocket } from "lucide-react";
import { useMemo, useState } from "react";
import { FormProvider, useForm, useFormContext } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";

import { Button } from "@/components/Controls";
import { PageHeader } from "@/components/PageHeader";
import { Stepper, type StepperStep } from "@/components/Stepper";
import { StatusBadge } from "@/components/StatusBadge";
import { useSession } from "@/features/auth/session";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { PROJECT_TYPE_LABEL } from "@/lib/sessions";

import {
  errorMessage,
  useArchitects,
  useCatalogVersions,
  useOffices,
  usePersons,
  useRefreshProject,
  useSuppliers,
} from "../queries";
import { DistintaSdPicker } from "../DistintaSdPicker";
import type { ProjectDetail } from "../types";
import { DefinitionList, SectionCard } from "../ui";
import {
  commonPayload,
  EMPTY_VALUES,
  missingReasons,
  STEP_FIELDS,
  type ProjectFormValues,
} from "./formTypes";
import { StepAnagrafica, StepCatalogo, StepOrganizzazione, StepPianificazione } from "./Steps";

const STEPS: StepperStep[] = [
  { key: "anagrafica", label: "Anagrafica", description: "Nome, descrizione, riferimenti" },
  { key: "organizzazione", label: "Organizzazione", description: "Ufficio, PM, architetti" },
  { key: "pianificazione", label: "Pianificazione", description: "Date e prima verifica" },
  { key: "catalogo", label: "Catalogo", description: "Applicabilità dei controlli" },
  { key: "riepilogo", label: "Riepilogo", description: "Controlla e crea" },
];

export function ProjectWizardPage() {
  const { session } = useSession();
  const navigate = useNavigate();
  const refresh = useRefreshProject();
  const [step, setStep] = useState(0);
  const [stepError, setStepError] = useState<string | null>(null);
  const form = useForm<ProjectFormValues>({
    defaultValues: { ...EMPTY_VALUES, owner: session ? String(session.id) : "" },
    mode: "onChange",
  });
  const current = STEPS[step] as StepperStep;
  const isLast = step === STEPS.length - 1;

  const create = useMutation({
    mutationFn: (values: ProjectFormValues) =>
      api.post<ProjectDetail>("/projects", {
        ...commonPayload(values),
        owner: Number(values.owner),
        first_verification_date: values.first_verification_date,
        catalog_version: values.catalog_version || undefined,
        controls: Object.entries(values.controls)
          .filter(([, choice]) => !choice.applicable)
          .map(([definition, choice]) => ({
            definition,
            applicable: false,
            na_reason: choice.na_reason.trim(),
          })),
      }),
    onSuccess: async (project) => {
      await refresh();
      navigate(`/progetti/${project.id}`, { state: { created: true } });
    },
  });

  async function next() {
    setStepError(null);
    const fields = STEP_FIELDS[current.key];
    if (fields && !(await form.trigger(fields))) return;
    if (current.key === "catalogo" && missingReasons(form.getValues()).length > 0) {
      setStepError("Indica il motivo per ogni controllo non applicabile (regola R7).");
      return;
    }
    setStep((value) => Math.min(value + 1, STEPS.length - 1));
  }

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Controlli · Censimento"
        title="Nuovo progetto"
        description="Censisci il progetto in cinque passi: alla fine viene creato e viene pianificata la prima verifica."
        actions={
          <Link
            to="/progetti"
            className="inline-flex min-h-9 items-center gap-2 rounded-md border border-input bg-background px-3 py-2 text-sm font-medium hover:bg-muted"
          >
            <ArrowLeft className="size-4" aria-hidden /> Annulla
          </Link>
        }
      />
      <Stepper steps={STEPS} current={step} onSelect={setStep} />
      <FormProvider {...form}>
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            if (isLast) create.mutate(form.getValues());
            else void next();
          }}
          className="rounded-xl border border-border bg-card p-6 shadow-subtle md:p-8"
          aria-label={`Passo ${step + 1} di ${STEPS.length}: ${current.label}`}
        >
          {current.key === "anagrafica" && (
            <div className="space-y-6">
              <DistintaSdPicker
                initialUrl={form.watch("distinta_sd_url")}
                linkedSd={
                  form.watch("distinta_sd_id")
                    ? {
                        id: form.watch("distinta_sd_id") as number,
                        name: form.watch("name"),
                        url: form.watch("distinta_sd_url"),
                        redmineProjectId: form.watch("redmine_project_id"),
                      }
                    : null
                }
                onSelect={(sd) => {
                  form.setValue("name", sd.name, { shouldValidate: true, shouldDirty: true });
                  form.setValue("distinta_sd_id", sd.id, { shouldDirty: true });
                  form.setValue("distinta_sd_url", sd.url, { shouldDirty: true });
                  form.setValue("redmine_project_id", sd.redmineProjectId, { shouldDirty: true });
                  form.setValue(
                    "distinta_cis",
                    sd.configurationItems.map((c) => ({ id: c.id, name: c.name })),
                    { shouldDirty: true },
                  );
                }}
              />
              <StepAnagrafica />
            </div>
          )}
          {current.key === "organizzazione" && <StepOrganizzazione />}
          {current.key === "pianificazione" && <StepPianificazione />}
          {current.key === "catalogo" && <StepCatalogo />}
          {current.key === "riepilogo" && <Summary />}

          {stepError && (
            <p role="alert" className="mt-5 rounded-lg bg-danger-subtle p-3 text-sm text-danger">
              {stepError}
            </p>
          )}
          {create.isError && (
            <p role="alert" className="mt-5 rounded-lg bg-danger-subtle p-3 text-sm text-danger">
              {errorMessage(create.error)}
            </p>
          )}

          <div className="mt-8 flex items-center justify-between gap-3 border-t border-border pt-5">
            <Button
              type="button"
              variant="secondary"
              disabled={step === 0 || create.isPending}
              onClick={() => setStep((value) => Math.max(value - 1, 0))}
            >
              <ArrowLeft className="size-4" aria-hidden /> Indietro
            </Button>
            {isLast ? (
              <Button type="submit" variant="primary" disabled={create.isPending}>
                {create.isPending ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                ) : (
                  <Rocket className="size-4" aria-hidden />
                )}
                Crea progetto
              </Button>
            ) : (
              <Button type="submit" variant="primary">
                Avanti <ArrowRight className="size-4" aria-hidden />
              </Button>
            )}
          </div>
        </form>
      </FormProvider>
    </section>
  );
}

function Summary() {
  const { getValues } = useFormContext<ProjectFormValues>();
  const values = getValues();
  const offices = useOffices();
  const persons = usePersons();
  const suppliers = useSuppliers();
  const architects = useArchitects();
  const versions = useCatalogVersions();

  const lookup = useMemo(
    () => ({
      office: offices.data?.find((o) => o.id === values.change_office)?.name,
      pm: persons.data?.find((p) => p.id === values.pm)?.full_name,
      owner: architects.data?.find((a) => String(a.id) === values.owner)?.full_name,
      coArchitects: values.co_architects.map(
        (id) => architects.data?.find((a) => String(a.id) === id)?.full_name ?? id,
      ),
      suppliers: values.suppliers.map((id) => suppliers.data?.find((s) => s.id === id)?.name ?? id),
      version: versions.data?.find((v) => v.id === values.catalog_version),
    }),
    [offices.data, persons.data, architects.data, suppliers.data, versions.data, values],
  );
  const notApplicable = lookup.version
    ? lookup.version.definitions.filter((d) => values.controls[d.id]?.applicable === false)
    : [];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Riepilogo</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Controlla i dati: alla conferma il progetto viene creato come <strong>Attivo</strong> e
          viene pianificata la prima verifica.
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <SectionCard title="Anagrafica">
          <DefinitionList
            items={[
              ["Nome", <strong key="n">{values.name}</strong>],
              ["Descrizione", values.description || null],
              ["Tipologia", PROJECT_TYPE_LABEL[values.type] ?? null],
              ["ID demand", values.demand_id || null],
              [
                "Riferimenti",
                values.links.filter((l) => l.url).length
                  ? values.links
                      .filter((l) => l.url)
                      .map((l) => l.label || l.url)
                      .join(", ")
                  : null,
              ],
            ]}
          />
        </SectionCard>
        <SectionCard title="Organizzazione">
          <DefinitionList
            items={[
              ["Ufficio Change", lookup.office ?? null],
              ["Project Manager", lookup.pm ?? <span className="text-warn">Da completare</span>],
              ["Architetto", lookup.owner ?? null],
              ["Co-architetti", lookup.coArchitects.join(", ") || null],
              ["Fornitori", lookup.suppliers.join(", ") || null],
            ]}
          />
        </SectionCard>
        <SectionCard title="Pianificazione">
          <DefinitionList
            items={[
              ["Avvio", formatDate(values.start_date || null)],
              ["Go-live", formatDate(values.golive_planned_date || null)],
              ["Fine prevista", formatDate(values.end_planned_date || null)],
              [
                "Prima verifica",
                <strong key="f" data-testid="summary-first-verification">
                  {formatDate(values.first_verification_date || null)}
                </strong>,
              ],
            ]}
          />
        </SectionCard>
        <SectionCard title="Catalogo e applicabilità">
          <DefinitionList
            items={[
              ["Versione", lookup.version?.code ?? null],
              [
                "Controlli",
                lookup.version
                  ? `${lookup.version.definitions.length - notApplicable.length} applicabili · ${notApplicable.length} non applicabili`
                  : null,
              ],
            ]}
          />
          {notApplicable.length > 0 && (
            <ul className="mt-4 space-y-2 border-t border-border pt-4 text-sm">
              {notApplicable.map((d) => (
                <li key={d.id} className="flex flex-wrap items-baseline gap-2">
                  <span className="font-mono font-semibold">{d.code}</span>
                  <StatusBadge status="NON_APPLICABILE" />
                  <span className="text-muted-foreground">{values.controls[d.id]?.na_reason}</span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
