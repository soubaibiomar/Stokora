"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AlertTriangle,
  BarChart3,
  CalendarDays,
  CalendarRange,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  ClipboardCheck,
  Database,
  Clock3,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  Package,
  Settings,
  ShoppingCart,
  Sparkles,
  TrendingUp,
  X,
} from "lucide-react";
import { useSession } from "./SessionContext";
import { useWorkspace } from "./WorkspaceContext";
import { useModal } from "./ui/overlays";
import { cx } from "./ui/primitives";
import { formatBusinessDate, formatIsoDateTimeFr } from "@/lib/format";
import { roleLabel, siteLabel, sitesScopeLabel } from "@/lib/labels";
import { DUR, EASE, STAGGER, gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean | "true" }>;
  /** Internal business requirement code — shown as quiet metadata only. */
  code?: string;
}

export const NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  { title: "Pilotage", items: [{ href: "/", label: "Vue d'ensemble", icon: LayoutDashboard }] },
  {
    title: "Analytique",
    items: [
      { href: "/stocks", label: "Stocks", icon: Package, code: "A01" },
      { href: "/ruptures-surstocks", label: "Ruptures et surstocks", icon: AlertTriangle, code: "A01" },
      { href: "/ventes", label: "Ventes", icon: BarChart3, code: "A02" },
      { href: "/saisonnalite-evenements", label: "Saisonnalité et événements", icon: CalendarRange, code: "A02" },
      { href: "/donnees-reelles", label: "Données réelles", icon: Database },
    ],
  },
  {
    title: "Intelligence prédictive",
    items: [
      { href: "/previsions", label: "Prévisions 7 jours", icon: TrendingUp, code: "P01" },
      { href: "/previsions-saisonnieres", label: "Prévisions saisonnières", icon: Sparkles, code: "P02" },
    ],
  },
  {
    title: "Décisions",
    items: [
      { href: "/reapprovisionnement", label: "Réapprovisionnement", icon: ShoppingCart, code: "D01" },
      { href: "/decisions", label: "Validations et audit", icon: ClipboardCheck, code: "D01" },
    ],
  },
  { title: "Espace utilisateur", items: [{ href: "/parametres", label: "Paramètres", icon: Settings }] },
];

function findRoute(pathname: string) {
  for (const g of NAV_GROUPS) {
    const item = g.items.find((i) => i.href === pathname);
    if (item) return { group: g.title, item };
  }
  return null;
}

const COLLAPSE_KEY = "stokora.sidebar.collapsed";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { session } = useSession();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const mainRef = useRef<HTMLDivElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);

  useEffect(() => {
    try {
      setCollapsed(window.localStorage.getItem(COLLAPSE_KEY) === "1");
    } catch {
      /* storage unavailable: keep default */
    }
  }, []);

  useEffect(() => setMobileOpen(false), [pathname]);

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    try {
      window.localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0");
    } catch {
      /* ignore */
    }
    // Width switches instantly (no layout tween); labels fade/slide in with transform + opacity only.
    requestAnimationFrame(() => {
      if (next || prefersReducedMotion() || !sidebarRef.current) return;
      gsap.fromTo(
        sidebarRef.current.querySelectorAll("[data-nav-label]"),
        { opacity: 0, x: -6 },
        { opacity: 1, x: 0, duration: DUR.component, ease: EASE.out, stagger: 0.012, clearProps: "transform,opacity" }
      );
    });
  };

  // Route transition: short fade/rise of the content frame on every navigation.
  useGSAP(
    () => {
      if (!mainRef.current || prefersReducedMotion()) return;
      gsap.fromTo(
        mainRef.current,
        { opacity: 0, y: 8 },
        { opacity: 1, y: 0, duration: DUR.route, ease: EASE.out, clearProps: "transform,opacity" }
      );
    },
    { dependencies: [pathname], scope: mainRef }
  );

  if (pathname === "/connexion") return <>{children}</>;

  const route = findRoute(pathname);

  return (
    <div className="flex min-h-screen w-full bg-canvas">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[100] focus:rounded-lg focus:bg-surface focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-ink focus:shadow-lg"
      >
        Aller au contenu
      </a>

      {/* Desktop sidebar: the outer column stretches to the page height (midnight background), the inner panel stays sticky. */}
      <div className={cx("hidden shrink-0 bg-midnight lg:block", collapsed ? "w-[var(--stk-sidebar-collapsed)]" : "w-[var(--stk-sidebar)]")}>
      <aside
        ref={sidebarRef}
        aria-label="Navigation principale"
        className="sticky top-0 flex h-screen w-full flex-col text-white"
      >
        <div className={cx("flex h-16 shrink-0 items-center border-b border-white/8", collapsed ? "justify-center px-2" : "px-5")}>
          <Link href="/" aria-label="STOKORA — vue d'ensemble" className="flex min-w-0 items-center rounded-lg">
            <BrandMark compact={collapsed} />
          </Link>
        </div>
        <SidebarNav pathname={pathname} collapsed={collapsed} />
        <div className={cx("shrink-0 border-t border-white/8 p-3", collapsed && "flex justify-center")}>
          <button
            type="button"
            onClick={toggleCollapsed}
            aria-expanded={!collapsed}
            aria-label={collapsed ? "Déplier la navigation" : "Replier la navigation"}
            className={cx(
              "flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-white/60 hover:bg-white/8 hover:text-white",
              !collapsed && "w-full"
            )}
          >
            {collapsed ? <ChevronsRight className="h-4 w-4" aria-hidden /> : <ChevronsLeft className="h-4 w-4" aria-hidden />}
            {!collapsed && <span data-nav-label>Replier</span>}
          </button>
        </div>
      </aside>
      </div>

      <MobileNav open={mobileOpen} onClose={() => setMobileOpen(false)} pathname={pathname} />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar route={route} onOpenMenu={() => setMobileOpen(true)} />
        <main id="contenu" tabIndex={-1} className="w-full flex-1 focus:outline-none">
          <div ref={mainRef} className="mx-auto w-full max-w-[1520px] px-4 pb-14 pt-6 sm:px-6 lg:px-8 lg:pt-8">
            {session ? children : <ShellPlaceholder />}
          </div>
        </main>
      </div>
    </div>
  );
}

function ShellPlaceholder() {
  return (
    <div aria-busy="true" aria-live="polite" className="space-y-4">
      <span className="sr-only">Vérification de la session</span>
      <div className="h-8 w-64 animate-pulse rounded-lg bg-sunken" />
      <div className="h-28 animate-pulse rounded-[18px] bg-sunken" />
      <div className="grid gap-4 md:grid-cols-3">
        <div className="h-40 animate-pulse rounded-[18px] bg-sunken" />
        <div className="h-40 animate-pulse rounded-[18px] bg-sunken md:col-span-2" />
      </div>
    </div>
  );
}

export function BrandMark({ compact = false }: { compact?: boolean }) {
  // Approved logo asset (07_REFERENCES/branding), shown on a white plate so its original colours stay intact on midnight.
  return (
    <span
      className={cx(
        "flex shrink-0 items-center overflow-hidden rounded-[10px] bg-white",
        compact ? "h-10 w-10 justify-start px-1" : "h-10 px-2"
      )}
    >
      <img
        src="/brand/stokora-logo-transparent-fidele.png"
        alt={compact ? "STOKORA" : "STOKORA — Inventory Intelligence Platform"}
        className="h-8 w-auto max-w-none object-contain"
      />
    </span>
  );
}

function SidebarNav({ pathname, collapsed, onNavigate }: { pathname: string; collapsed: boolean; onNavigate?: () => void }) {
  return (
    <nav aria-label="Sections" className={cx("flex-1 px-3 py-4", collapsed ? "overflow-visible" : "overflow-y-auto")}>
      <div className="space-y-5">
        {NAV_GROUPS.map((group, gi) => (
          <div key={group.title} role="group" aria-labelledby={`nav-g${gi}`}>
            <p
              id={`nav-g${gi}`}
              className={cx(
                "px-3 pb-1.5 text-[10.5px] font-bold uppercase tracking-[0.12em] text-white/40",
                collapsed && "sr-only"
              )}
            >
              {group.title}
            </p>
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active = pathname === item.href;
                const Icon = item.icon;
                return (
                  <li key={item.href} className="group/nav relative">
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      aria-label={collapsed ? item.label : undefined}
                      className={cx(
                        "relative flex items-center gap-3 rounded-[10px] text-[13.5px] font-medium transition-colors duration-150",
                        collapsed ? "mx-auto h-10 w-10 justify-center" : "px-3 py-2",
                        active ? "bg-white/[0.09] text-white" : "text-white/65 hover:bg-white/[0.05] hover:text-white"
                      )}
                    >
                      {active && <span aria-hidden className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-sky" />}
                      <Icon className={cx("h-[18px] w-[18px] shrink-0", active ? "text-sky" : "text-white/55")} aria-hidden="true" />
                      {!collapsed && (
                        <>
                          <span data-nav-label className="min-w-0 flex-1 truncate">
                            {item.label}
                          </span>
                          {item.code && (
                            <span data-nav-label className="text-[10px] font-semibold tracking-wide text-white/30">
                              {item.code}
                            </span>
                          )}
                        </>
                      )}
                    </Link>
                    {collapsed && (
                      <span
                        aria-hidden
                        className="pointer-events-none absolute left-[calc(100%+10px)] top-1/2 z-50 -translate-y-1/2 whitespace-nowrap rounded-md bg-ink px-2.5 py-1.5 text-xs font-medium text-white opacity-0 shadow-lg transition-opacity duration-150 group-hover/nav:opacity-100 group-focus-within/nav:opacity-100"
                      >
                        {item.label}
                        {item.code && <span className="ml-1.5 text-white/50">{item.code}</span>}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
    </nav>
  );
}

function MobileNav({ open, onClose, pathname }: { open: boolean; onClose: () => void; pathname: string }) {
  const panelRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);
  useModal(open, onClose, panelRef, backdropRef, "drawer-left");
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 lg:hidden">
      <div ref={backdropRef} aria-hidden="true" onClick={onClose} className="absolute inset-0 bg-midnight/55" />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="Menu de navigation"
        tabIndex={-1}
        className="absolute inset-y-0 left-0 flex w-[296px] max-w-[86vw] flex-col bg-midnight text-white shadow-2xl"
      >
        <div className="flex h-16 shrink-0 items-center justify-between border-b border-white/8 px-4">
          <BrandMark />
          <button
            type="button"
            onClick={onClose}
            aria-label="Fermer le menu"
            className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-white/70 hover:bg-white/10 hover:text-white"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>
        <SidebarNav pathname={pathname} collapsed={false} onNavigate={onClose} />
      </div>
    </div>
  );
}

function TopBar({ route, onOpenMenu }: { route: ReturnType<typeof findRoute>; onOpenMenu: () => void }) {
  const { session, selectedDataset, setSelectedDataset } = useSession();
  const { snapshot, businessDate } = useWorkspace();

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface/90 backdrop-blur-md">
      <div className="flex h-16 items-center gap-3 px-4 sm:px-6 lg:px-8">
        <button
          type="button"
          onClick={onOpenMenu}
          aria-label="Ouvrir le menu de navigation"
          className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] border border-line-2 text-ink hover:bg-sunken lg:hidden"
        >
          <Menu className="h-5 w-5" aria-hidden />
        </button>

        <nav aria-label="Fil d'Ariane" className="min-w-0 flex-1">
          <ol className="flex min-w-0 items-center gap-1.5 text-[13px]">
            <li className="hidden shrink-0 text-ink-3 sm:block">{route?.group ?? "STOKORA"}</li>
            <li aria-hidden className="hidden text-ink-4 sm:block">
              <ChevronRight className="h-3.5 w-3.5" />
            </li>
            <li className="min-w-0 truncate font-semibold text-ink" aria-current="page">
              {route?.item.label ?? ""}
            </li>
          </ol>
        </nav>

        <div className="flex shrink-0 items-center gap-2">
          {session && (
            <span className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 text-xs text-ink-2 xl:inline-flex">
              <span className="font-semibold text-ink">Espace {session.tenant_id}</span>
              <span aria-hidden className="text-ink-4">·</span>
              <MapPin className="h-3.5 w-3.5 text-ink-3" aria-hidden />
              <span title={session.sites.map(siteLabel).join(", ") || undefined}>{sitesScopeLabel(session.sites)}</span>
            </span>
          )}
          {businessDate && (
            <span
              className="hidden items-center gap-1.5 rounded-full bg-lavender px-3 py-1.5 text-xs text-indigo-strong md:inline-flex"
              title="Dernière origine de prévision complète du jeu de données simulé"
            >
              <CalendarDays className="h-3.5 w-3.5" aria-hidden />
              <span>
                Date métier simulée <strong className="font-semibold">{formatBusinessDate(businessDate)}</strong>
              </span>
            </span>
          )}
          {snapshot && (
            <span className="hidden items-center gap-1.5 text-xs text-ink-3 2xl:inline-flex" title={`Snapshot ${snapshot.snapshot_id}`}>
              <Clock3 className="h-3.5 w-3.5" aria-hidden />
              Publié le {formatIsoDateTimeFr(snapshot.published_at)}
            </span>
          )}
          {session && session.datasets.length > 1 && (
            <label className="hidden items-center gap-2 text-xs text-ink-3 md:flex">
              <span className="sr-only">Jeu de données</span>
              <select
                value={selectedDataset}
                onChange={(e) => setSelectedDataset(e.target.value)}
                className="field field-select h-8 max-w-[180px] py-0 text-xs"
              >
                {session.datasets.map((ds) => (
                  <option key={ds} value={ds}>
                    {ds.replace("simulator:sim-spec-v1-", "")}
                  </option>
                ))}
              </select>
            </label>
          )}
          <ProfileMenu />
        </div>
      </div>
    </header>
  );
}

function ProfileMenu() {
  const { session, logout } = useSession();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const btnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        btnRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    if (menuRef.current && !prefersReducedMotion()) {
      gsap.fromTo(menuRef.current, { opacity: 0, y: -6 }, { opacity: 1, y: 0, duration: DUR.component, ease: EASE.out, clearProps: "transform,opacity" });
      gsap.fromTo(menuRef.current.querySelectorAll("[data-menu-item]"), { opacity: 0 }, { opacity: 1, duration: DUR.component, stagger: STAGGER.tight, clearProps: "opacity" });
    }
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!session) return null;
  const initials = session.sub.slice(0, 2).toUpperCase();

  return (
    <div ref={ref} className="relative">
      <button
        ref={btnRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls="profile-menu"
        aria-label={`Profil ${session.sub} — ouvrir le menu`}
        className="flex items-center gap-2 rounded-full border border-line bg-surface py-1 pl-1 pr-1 hover:border-line-2 hover:bg-surface-2 sm:pr-2.5"
      >
        <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo text-[11px] font-bold text-white">
          {initials}
        </span>
        <span aria-hidden className="hidden text-left sm:block">
          <span className="block max-w-[120px] truncate text-xs font-semibold leading-tight text-ink">{session.sub}</span>
          <span className="block text-[11px] leading-tight text-ink-3">{session.roles.map(roleLabel).join(", ")}</span>
        </span>
      </button>
      {open && (
        <div
          ref={menuRef}
          id="profile-menu"
          className="absolute right-0 top-[calc(100%+8px)] z-50 w-72 overflow-hidden rounded-[14px] border border-line bg-surface shadow-[var(--stk-shadow-3)]"
        >
          <div data-menu-item className="border-b border-line px-4 py-3">
            <p className="text-sm font-semibold text-ink">{session.sub}</p>
            <p className="mt-0.5 text-xs text-ink-3">
              {session.roles.map(roleLabel).join(", ")} · Espace {session.tenant_id}
            </p>
            <p className="mt-1 text-xs text-ink-3">Sites : {session.sites.length ? session.sites.map(siteLabel).join(", ") : "tous les sites de l’espace"}</p>
          </div>
          <div className="p-1.5">
            <Link
              data-menu-item
              href="/parametres"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-2 hover:bg-sunken hover:text-ink"
            >
              <Settings className="h-4 w-4 text-ink-3" aria-hidden />
              Paramètres et session
            </Link>
            <button
              data-menu-item
              type="button"
              onClick={() => {
                setOpen(false);
                void logout();
              }}
              className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm text-critical-ink hover:bg-critical-soft"
            >
              <LogOut className="h-4 w-4" aria-hidden />
              Se déconnecter
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
