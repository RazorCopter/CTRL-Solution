import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  BookMarked,
  ChevronDown,
  Clock,
  Columns3,
  Gavel,
  Contact,
  FileText,
  Inbox,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  Search,
  Settings,
  Sun,
  Upload,
  UserRound,
  X,
} from "lucide-react";

import { BrandLogo } from "@/components/BrandLogo";
import { RedmineBridgeWizard } from "@/components/RedmineBridgeWizard";
import { useSession } from "@/features/auth/session";
import { canAdminister, canGenerateReports, canRunImports } from "@/lib/permissions";
import { applyTheme, cn, readStoredTheme, type Theme } from "@/lib/utils";
import { APP_VERSION } from "@/lib/version";

const NAV = [
  { to: "/", label: "nav.dashboard", icon: LayoutDashboard, group: "nav.groupOverview" },
  { to: "/intake", label: "nav.intake", icon: Inbox, group: "nav.groupControls" },
  { to: "/progetti", label: "nav.projects", icon: Columns3 },
  { to: "/debiti", label: "nav.governance", icon: Gavel },
  { to: "/effort", label: "nav.effort", icon: Clock },
  { to: "/report", label: "nav.reports", icon: FileText, requires: "reports" },
  { to: "/catalogo", label: "nav.catalog", icon: BookMarked, group: "nav.groupConfig" },
  { to: "/anagrafiche", label: "nav.registry", icon: Contact },
  { to: "/import", label: "nav.import", icon: Upload, requires: "imports" },
] as const;

const linkClasses = (isActive: boolean) =>
  cn(
    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors duration-fast ease-out-soft",
    isActive
      ? "bg-accent-subtle font-medium text-accent"
      : "text-muted-foreground hover:bg-muted hover:text-foreground",
  );

export function AppShell({ onOpenCommandPalette }: { onOpenCommandPalette: () => void }) {
  const { t } = useTranslation();
  const { session, signOut } = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("ag.sidebar.collapsed") === "true";
    } catch {
      return false;
    }
  });
  const [drawer, setDrawer] = useState(false);
  const [theme, setTheme] = useState<Theme>(readStoredTheme);

  useEffect(() => applyTheme(theme), [theme]);
  useEffect(() => {
    try {
      localStorage.setItem("ag.sidebar.collapsed", String(collapsed));
    } catch {
      /* storage unavailable */
    }
  }, [collapsed]);

  // Il drawer è una sovrapposizione: cambiare pagina lo richiude, altrimenti resta sopra
  // il contenuto appena aperto.
  useEffect(() => setDrawer(false), [location.pathname]);
  useEffect(() => {
    if (!drawer) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawer(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);

  const visibleNav = NAV.filter(
    (item) =>
      !("requires" in item) ||
      (item.requires === "reports" ? canGenerateReports(session) : canRunImports(session)),
  );
  const currentPage =
    NAV.find(({ to }) => to !== "/" && location.pathname.startsWith(to))?.label ??
    (location.pathname === "/audit"
      ? "nav.audit"
      : location.pathname === "/amministrazione"
        ? "nav.admin"
        : location.pathname === "/impostazioni"
          ? "nav.settings"
          : "nav.dashboard");

  /** Voci di navigazione. `compact` mostra le sole icone (rail desktop ridotto). */
  const navItems = (compact: boolean) => (
    <>
      {visibleNav.map((item) => (
        <div key={item.to}>
          {"group" in item && !compact && (
            <p className="px-2.5 pb-2 pt-5 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground first:pt-1">
              {t(item.group)}
            </p>
          )}
          <NavLink
            to={item.to}
            end={item.to === "/"}
            className={({ isActive }) => linkClasses(isActive)}
            title={t(item.label)}
            aria-label={t(item.label)}
          >
            <item.icon className="size-4 shrink-0" aria-hidden />
            {!compact && <span className="truncate">{t(item.label)}</span>}
          </NavLink>
        </div>
      ))}
      {session?.is_admin && (
        <NavLink
          to="/audit"
          title={t("nav.audit")}
          aria-label={t("nav.audit")}
          className={({ isActive }) => linkClasses(isActive)}
        >
          <ScrollText className="size-4 shrink-0" aria-hidden />
          {!compact && <span className="truncate">{t("nav.audit")}</span>}
        </NavLink>
      )}
      {canAdminister(session) && (
        <NavLink
          to="/amministrazione"
          title={t("nav.admin")}
          aria-label={t("nav.admin")}
          className={({ isActive }) => linkClasses(isActive)}
        >
          <Settings className="size-4 shrink-0" aria-hidden />
          {!compact && <span className="truncate">{t("nav.admin")}</span>}
        </NavLink>
      )}
    </>
  );

  return (
    // `overflow-hidden`: la finestra non deve avere una seconda barra di scorrimento
    // oltre a quella di `main`, altrimenti scorrendo si porta via header e sidebar.
    <div className="flex h-full overflow-hidden">
      {/*
        Sotto `md` la barra laterale non c'è: la navigazione passa dal drawer. Prima restava un
        rail di sole icone, con etichette e gruppi nascosti — su telefono era una colonna di
        simboli che rubava larghezza al contenuto.
      */}
      <aside
        className={cn(
          "ease-out-soft hidden shrink-0 flex-col border-r border-border bg-card transition-[width] duration-base md:flex",
          collapsed ? "w-16" : "w-64",
        )}
      >
        <div className="flex h-16 items-center gap-3 border-b border-border px-4">
          {collapsed ? (
            <BrandLogo variant="icon" className="size-9 shrink-0" alt={t("app.name")} />
          ) : (
            // Il cap di larghezza deve restare sopra la larghezza naturale a questa altezza
            // (il marchio ha rapporto ~4,4:1), altrimenti il logo viene compresso.
            <BrandLogo className="h-9 shrink-0 md:max-w-[11rem]" alt={t("app.name")} />
          )}
          <span className="sr-only">{t("app.name")}</span>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto p-2" aria-label={t("app.name")}>
          {navItems(collapsed)}
        </nav>

        <button
          type="button"
          onClick={() => setCollapsed((value) => !value)}
          className="m-2 flex items-center gap-2 rounded-md px-2.5 py-2 text-sm text-muted-foreground transition-colors duration-fast hover:bg-muted"
          aria-label={collapsed ? "Espandi il menu" : "Riduci il menu"}
        >
          {collapsed ? (
            <PanelLeftOpen className="size-4" aria-hidden />
          ) : (
            <>
              <PanelLeftClose className="size-4" aria-hidden />
              <span>Riduci</span>
              <span
                className="ml-auto font-mono text-[11px] text-muted-foreground/80"
                data-testid="app-version"
              >
                v{APP_VERSION}
              </span>
            </>
          )}
        </button>
      </aside>

      {/* Drawer di navigazione (solo mobile). */}
      {drawer && (
        <div className="fixed inset-0 z-50 md:hidden">
          <button
            type="button"
            aria-label={t("nav.closeMenu")}
            onClick={() => setDrawer(false)}
            className="absolute inset-0 animate-fade-in bg-background/80"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t("app.name")}
            className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] animate-slide-in-left flex-col border-r border-border bg-card shadow-raised"
          >
            <div className="flex h-16 items-center justify-between gap-3 border-b border-border px-4">
              <BrandLogo className="h-9 shrink-0" alt={t("app.name")} />
              <button
                type="button"
                onClick={() => setDrawer(false)}
                aria-label={t("nav.closeMenu")}
                className="flex size-9 items-center justify-center rounded-md border border-input transition-colors duration-fast hover:bg-muted"
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>
            <nav className="flex-1 space-y-0.5 overflow-y-auto p-2" aria-label={t("app.name")}>
              {navItems(false)}
            </nav>
            <div className="border-t border-border px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
              {t("app.name")} · v{APP_VERSION}
            </div>
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center gap-2 border-b border-border bg-card px-3 md:gap-3 md:px-7">
          <button
            type="button"
            onClick={() => setDrawer(true)}
            aria-label={t("nav.openMenu")}
            aria-expanded={drawer}
            className="flex size-9 shrink-0 items-center justify-center rounded-md border border-input transition-colors duration-fast hover:bg-muted md:hidden"
          >
            <Menu className="size-4" aria-hidden />
          </button>
          <div className="hidden min-w-40 text-sm font-medium text-foreground lg:block">
            {t(currentPage)}
          </div>
          <button
            type="button"
            onClick={onOpenCommandPalette}
            className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-md border border-input bg-sunken px-3 text-sm text-muted-foreground transition-colors duration-fast hover:bg-muted md:max-w-md"
          >
            <Search className="size-4 shrink-0" aria-hidden />
            <span className="truncate">{t("app.commandPalette")}</span>
            <kbd className="ml-auto hidden shrink-0 whitespace-nowrap rounded border border-border px-1.5 font-mono text-2xs md:inline">
              Ctrl K
            </kbd>
          </button>

          <button
            type="button"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            className="ml-auto flex size-9 shrink-0 items-center justify-center rounded-md border border-input transition-colors duration-fast hover:bg-muted"
            aria-label={theme === "dark" ? t("app.theme.light") : t("app.theme.dark")}
          >
            {theme === "dark" ? (
              <Sun className="size-4" aria-hidden />
            ) : (
              <Moon className="size-4" aria-hidden />
            )}
          </button>

          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <button
                type="button"
                aria-label="Menu account"
                className="flex h-9 shrink-0 items-center gap-2 rounded-md border border-input px-2 text-sm transition-colors duration-fast hover:bg-muted"
              >
                <UserRound className="size-4" aria-hidden />
                <span className="hidden max-w-32 truncate sm:inline">
                  {session?.full_name || session?.username}
                </span>
                <ChevronDown
                  className="hidden size-3.5 text-muted-foreground sm:inline"
                  aria-hidden
                />
              </button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content
                align="end"
                sideOffset={6}
                className="z-50 min-w-48 animate-slide-up rounded-lg border border-border bg-card p-1 text-sm shadow-raised"
              >
                <DropdownMenu.Label className="px-3 py-2 text-xs text-muted-foreground">
                  {session?.username}
                </DropdownMenu.Label>
                <DropdownMenu.Separator className="my-1 h-px bg-border" />
                <DropdownMenu.Item
                  onSelect={() => navigate("/impostazioni")}
                  className="flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 outline-none focus:bg-muted"
                >
                  <Settings className="size-4" aria-hidden />
                  {t("nav.settings")}
                </DropdownMenu.Item>
                <DropdownMenu.Item
                  onSelect={() => void signOut()}
                  className="flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 outline-none focus:bg-muted"
                >
                  <LogOut className="size-4" aria-hidden />
                  {t("auth.signOut")}
                </DropdownMenu.Item>
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        </header>

        {/* `relative`: ancora qui gli elementi in position:absolute dei contenuti (per
            esempio le etichette .sr-only), che altrimenti si riferirebbero al viewport e
            sfuggirebbero a questo scroller allungando il documento. */}
        <main className="relative min-h-0 flex-1 overflow-auto p-4 md:p-7">
          <div className="mx-auto w-full max-w-[1600px]">
            <Outlet />
          </div>
        </main>
      </div>
      <RedmineBridgeWizard />
    </div>
  );
}
