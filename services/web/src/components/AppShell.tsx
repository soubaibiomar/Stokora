"use client";

import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarRange,
  ChevronsLeft,
  ChevronsRight,
  ClipboardCheck,
  Database,
  Home,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  Package,
  Search,
  Settings,
  ShoppingCart,
  Sparkles,
  TrendingUp,
  UserRound,
  X,
} from "lucide-react";
import { useSession } from "./SessionContext";
import { useWorkspace } from "./WorkspaceContext";
import { useModal } from "./ui/overlays";
import { cx } from "./ui/primitives";
import { StokoraLogo } from "./brand/StokoraLogo";
import { DataSourceMenu } from "./DataSourceMenu";
import { apiClient } from "@/lib/api-client";
import { formatIsoDateTimeFr } from "@/lib/format";
import { roleLabel, siteLabel, sitesScopeLabel } from "@/lib/labels";
import { DUR, EASE, STAGGER, gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean | "true"; strokeWidth?: number }>;
}

/** Eleven destinations (ten business pages + validated real data), separated into four quiet groups (no group titles — hairline separators only). */
export const NAV_GROUPS: Array<{ id: string; items: NavItem[] }> = [
  {
    id: "pilotage",
    items: [
      { href: "/", label: "Vue d'ensemble", icon: LayoutDashboard },
      { href: "/stocks", label: "Gestion des stocks", icon: Package },
      { href: "/ruptures-surstocks", label: "Ruptures et surstocks", icon: AlertTriangle },
      { href: "/ventes", label: "Analyse des ventes", icon: BarChart3 },
      { href: "/saisonnalite-evenements", label: "Saisonnalité & événements", icon: CalendarRange },
      { href: "/donnees-reelles", label: "Données réelles", icon: Database },
    ],
  },
  {
    id: "previsions",
    items: [
      { href: "/previsions", label: "Prévisions 7 jours", icon: TrendingUp },
      { href: "/previsions-saisonnieres", label: "Prévisions saisonnières", icon: Sparkles },
    ],
  },
  {
    id: "decisions",
    items: [
      { href: "/reapprovisionnement", label: "Réapprovisionnement", icon: ShoppingCart },
      { href: "/decisions", label: "Validations & audit", icon: ClipboardCheck },
    ],
  },
  { id: "compte", items: [
    { href: "/telemetry", label: "Télémétrie Glass UI", icon: Activity },
    { href: "/parametres", label: "Profil et paramètres", icon: Settings },
  ] },
];

const BOTTOM_NAV: NavItem[] = [
  { href: "/", label: "Accueil", icon: Home },
  { href: "/stocks", label: "Stocks", icon: Package },
  { href: "/previsions", label: "Prévisions", icon: TrendingUp },
  { href: "/decisions", label: "Décisions", icon: ClipboardCheck },
  { href: "/parametres", label: "Profil", icon: UserRound },
];

function findRoute(pathname: string) {
  for (const g of NAV_GROUPS) {
    const item = g.items.find((i) => i.href === pathname);
    if (item) return item;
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
        { opacity: 0, x: -8 },
        { opacity: 1, x: 0, duration: DUR.component, ease: EASE.out, stagger: 0.014, clearProps: "transform,opacity" }
      );
    });
  };

  // Route transition: short fade/rise of the content frame on every navigation.
  useGSAP(
    () => {
      if (!mainRef.current || prefersReducedMotion()) return;
      gsap.fromTo(
        mainRef.current,
        { opacity: 0, y: 10 },
        { opacity: 1, y: 0, duration: DUR.route, ease: EASE.out, clearProps: "transform,opacity" }
      );
    },
    { dependencies: [pathname], scope: mainRef }
  );

  if (pathname === "/connexion") return <>{children}</>;

  return (
    <div className="app-backdrop flex min-h-screen w-full">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[100] focus:rounded-xl focus:bg-surface focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-ink focus:shadow-lg"
      >
        Aller au contenu
      </a>

      {/* Desktop sidebar: dark frosted glass, sticky. */}
      <div
        className={cx(
          "hidden shrink-0 border-r border-line bg-[#060f1e]/82 backdrop-blur-xl lg:block",
          collapsed ? "w-[var(--stk-sidebar-collapsed)]" : "w-[var(--stk-sidebar)]"
        )}
      >
        <aside ref={sidebarRef} aria-label="Navigation principale" className="sticky top-0 flex h-screen w-full flex-col overflow-hidden">
          <div className={cx("flex shrink-0 items-center", collapsed ? "h-[88px] justify-center" : "h-[100px] px-6")}>
            <Link href="/" aria-label="STOKORA — vue d'ensemble" className="flex min-w-0 items-center rounded-xl">
              {collapsed ? <StokoraLogo symbolOnly height={44} /> : <StokoraLogo surface="dark" height={52} />}
            </Link>
          </div>

          <SidebarNav pathname={pathname} collapsed={collapsed} />

          {/* Decorative lavender geometry (aria-hidden) */}
          <SidebarGeometry />

          <div className={cx("relative shrink-0 p-3", collapsed && "flex flex-col items-center gap-2")}>
            <button
              type="button"
              onClick={toggleCollapsed}
              aria-expanded={!collapsed}
              aria-label={collapsed ? "Déplier la navigation" : "Replier la navigation"}
              className={cx(
                "mt-1 flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-ink-3 transition-colors hover:bg-lavender hover:text-indigo-strong",
                !collapsed && "w-full"
              )}
            >
              {collapsed ? <ChevronsRight className="h-4 w-4" aria-hidden /> : <ChevronsLeft className="h-4 w-4" aria-hidden />}
              {!collapsed && <span data-nav-label>Replier la navigation</span>}
            </button>
          </div>
        </aside>
      </div>

      <MobileNav open={mobileOpen} onClose={() => setMobileOpen(false)} pathname={pathname} />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onOpenMenu={() => setMobileOpen(true)} />
        <main id="contenu" tabIndex={-1} className="w-full flex-1 focus:outline-none">
          <div
            ref={mainRef}
            className="mx-auto w-full max-w-[1560px] px-4 pb-[calc(var(--stk-bottom-nav)+28px)] pt-5 sm:px-6 lg:px-9 lg:pb-14 lg:pt-8"
          >
            {session ? children : <ShellPlaceholder />}
          </div>
        </main>
      </div>

      <BottomNav pathname={pathname} />
    </div>
  );
}

function ShellPlaceholder() {
  return (
    <div aria-busy="true" aria-live="polite" className="space-y-4">
      <span className="sr-only">Vérification de la session</span>
      <div className="h-8 w-64 animate-pulse rounded-xl bg-sunken" />
      <div className="h-28 animate-pulse rounded-[22px] bg-sunken" />
      <div className="grid gap-4 md:grid-cols-3">
        <div className="h-40 animate-pulse rounded-[22px] bg-sunken" />
        <div className="h-40 animate-pulse rounded-[22px] bg-sunken md:col-span-2" />
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- Sidebar */

function SidebarGeometry() {
  return (
    <div aria-hidden="true" className="pointer-events-none relative -mb-2 h-[132px] shrink-0">
      <svg viewBox="0 0 272 132" className="absolute inset-x-0 bottom-0 h-full w-full" preserveAspectRatio="xMidYMax slice">
        <defs>
          <linearGradient id="sb-g1" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#22d3ee" stopOpacity="0.16" />
            <stop offset="1" stopColor="#5b4cf0" stopOpacity="0.06" />
          </linearGradient>
          <linearGradient id="sb-g2" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0" stopColor="#14b8a6" stopOpacity="0.14" />
            <stop offset="1" stopColor="#14b8a6" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M-20 132 L-20 40 C40 60 90 120 300 70 L300 132 Z" fill="url(#sb-g1)" />
        <path d="M-20 132 L-20 92 C70 70 150 130 300 104 L300 132 Z" fill="url(#sb-g2)" />
      </svg>
    </div>
  );
}

function SidebarUser({ collapsed }: { collapsed: boolean }) {
  const { session, logout } = useSession();
  if (!session) return <div aria-hidden className={cx("rounded-2xl bg-lavender-2", collapsed ? "h-10 w-10" : "h-[60px]")} />;
  const initials = session.sub.slice(0, 2).toUpperCase();
  return (
    <div className={cx("flex items-center gap-3 rounded-2xl bg-lavender-2 p-2.5", collapsed && "bg-transparent p-0")}>
      <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-indigo text-[12px] font-bold text-white">
        {initials}
      </span>
      {!collapsed && (
        <>
          <span data-nav-label className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-bold leading-tight text-midnight">{session.sub}</span>
            <span className="block truncate text-[11.5px] leading-tight text-ink-3">{session.roles.map(roleLabel).join(", ")}</span>
          </span>
          <button
            type="button"
            onClick={() => void logout()}
            aria-label="Se déconnecter"
            title="Se déconnecter"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-ink-3 transition-colors hover:bg-critical-soft hover:text-critical-ink"
          >
            <LogOut className="h-[18px] w-[18px]" aria-hidden />
          </button>
        </>
      )}
    </div>
  );
}

function SidebarNav({ pathname, collapsed, onNavigate }: { pathname: string; collapsed: boolean; onNavigate?: () => void }) {
  const navRef = useRef<HTMLElement>(null);
  const indRef = useRef<HTMLSpanElement>(null);
  const firstRun = useRef(true);

  // Sliding active indicator (GSAP). Position is derived from the live DOM so it survives collapse/expand.
  useLayoutEffect(() => {
    const nav = navRef.current;
    const ind = indRef.current;
    if (!nav || !ind) return;
    const active = nav.querySelector<HTMLElement>('[aria-current="page"]');
    if (!active) {
      gsap.set(ind, { opacity: 0 });
      return;
    }
    const nr = nav.getBoundingClientRect();
    const ar = active.getBoundingClientRect();
    const to = { y: ar.top - nr.top + nav.scrollTop, x: ar.left - nr.left, width: ar.width, height: ar.height, opacity: 1 };
    if (firstRun.current || prefersReducedMotion()) {
      gsap.set(ind, to);
      firstRun.current = false;
    } else {
      gsap.to(ind, { ...to, duration: DUR.route * 0.8, ease: EASE.out, overwrite: "auto" });
    }
  }, [pathname, collapsed]);

  return (
    <nav ref={navRef} aria-label="Sections" className={cx("relative min-h-0 flex-1 px-2.5 pb-2", collapsed ? "overflow-visible" : "scroll-area overflow-y-auto")}>
      <span
        ref={indRef}
        aria-hidden="true"
        className="pointer-events-none absolute left-0 top-0 rounded-[12px] bg-[linear-gradient(135deg,#0891b2_0%,#5b4cf0_100%)] shadow-[0_10px_22px_-10px_rgba(34,211,238,0.45)]"
        style={{ opacity: 0 }}
      />
      {NAV_GROUPS.map((group, gi) => (
        <div key={group.id} className={cx(gi > 0 && "mx-2 mt-3 border-t border-line pt-3")}>
          <ul className={cx("space-y-1", gi > 0 && "-mx-2")}>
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
                      "relative z-[1] flex items-center gap-3 rounded-[12px] text-[14px] font-medium transition-colors duration-150",
                      collapsed ? "mx-auto h-11 w-11 justify-center" : "min-h-[46px] px-3.5 py-2.5",
                      active ? "font-semibold text-white" : "text-ink hover:bg-lavender-2 hover:text-midnight"
                    )}
                  >
                    <Icon className={cx("h-[20px] w-[20px] shrink-0", active ? "text-white" : "text-ink-2")} strokeWidth={1.8} aria-hidden="true" />
                    {!collapsed && (
                      <span data-nav-label className="min-w-0 flex-1 truncate">
                        {item.label}
                      </span>
                    )}
                  </Link>
                  {collapsed && (
                    <span
                      aria-hidden
                      className="pointer-events-none absolute left-[calc(100%+10px)] top-1/2 z-50 -translate-y-1/2 whitespace-nowrap rounded-lg border border-line-2 bg-[#091529] px-2.5 py-1.5 text-xs font-medium text-white opacity-0 shadow-lg transition-opacity duration-150 group-hover/nav:opacity-100 group-focus-within/nav:opacity-100"
                    >
                      {item.label}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

/* ---------------------------------------------------------------- Mobile */

function MobileNav({ open, onClose, pathname }: { open: boolean; onClose: () => void; pathname: string }) {
  const panelRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);
  useModal(open, onClose, panelRef, backdropRef, "drawer-left");
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 lg:hidden">
      <div ref={backdropRef} aria-hidden="true" onClick={onClose} className="absolute inset-0 bg-[#02060e]/70 backdrop-blur-[3px]" />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="Menu de navigation"
        tabIndex={-1}
        className="absolute inset-y-0 left-0 flex w-[308px] max-w-[88vw] flex-col border-r border-line bg-[#071122]/95 backdrop-blur-xl shadow-2xl"
      >
        <div className="flex h-[88px] shrink-0 items-center justify-between px-5">
          <StokoraLogo surface="dark" height={52} />
          <button
            type="button"
            onClick={onClose}
            aria-label="Fermer le menu"
            className="inline-flex h-11 w-11 items-center justify-center rounded-xl text-ink-3 hover:bg-lavender hover:text-indigo-strong"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>
        <SidebarNav pathname={pathname} collapsed={false} onNavigate={onClose} />
        <div className="shrink-0 border-t border-line p-3">
          <SidebarUser collapsed={false} />
        </div>
      </div>
    </div>
  );
}

function BottomNav({ pathname }: { pathname: string }) {
  const ref = useRef<HTMLElement>(null);
  const indRef = useRef<HTMLSpanElement>(null);
  const first = useRef(true);
  const activeHref = BOTTOM_NAV.find((i) => i.href === pathname)?.href ?? null;

  useLayoutEffect(() => {
    const nav = ref.current;
    const ind = indRef.current;
    if (!nav || !ind) return;
    const el = nav.querySelector<HTMLElement>('[aria-current="page"]');
    if (!el) {
      gsap.set(ind, { opacity: 0 });
      return;
    }
    const nr = nav.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    const to = { x: r.left - nr.left, width: r.width, opacity: 1 };
    if (first.current || prefersReducedMotion()) {
      gsap.set(ind, to);
      first.current = false;
    } else {
      gsap.to(ind, { ...to, duration: DUR.component, ease: EASE.out, overwrite: "auto" });
    }
  }, [activeHref]);

  return (
    <nav
      ref={ref}
      aria-label="Navigation mobile"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-[#060f1e]/92 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden"
    >
      <span ref={indRef} aria-hidden="true" className="pointer-events-none absolute left-0 top-1.5 h-[calc(var(--stk-bottom-nav)-14px)] rounded-2xl bg-lavender" style={{ opacity: 0 }} />
      <ul className="relative grid h-[var(--stk-bottom-nav)] grid-cols-5 items-center">
        {BOTTOM_NAV.map((item) => {
          const active = item.href === activeHref;
          const Icon = item.icon;
          return (
            <li key={item.href} className="flex justify-center">
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "relative flex min-h-[52px] w-full flex-col items-center justify-center gap-1 rounded-2xl text-[11px] font-semibold transition-colors",
                  active ? "text-indigo-strong" : "text-ink-3"
                )}
              >
                <Icon className="h-[22px] w-[22px]" strokeWidth={active ? 2.1 : 1.8} aria-hidden="true" />
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/* ---------------------------------------------------------------- Top bar */

function TopBar({ onOpenMenu }: { onOpenMenu: () => void }) {
  const { session, selectedDataset, setSelectedDataset } = useSession();
  const { snapshot } = useWorkspace();

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-[#060f1e]/78 backdrop-blur-xl">
      <div className="flex h-[68px] items-center gap-3 px-4 sm:px-6 lg:h-[var(--stk-topbar)] lg:gap-4 lg:px-9">
        <button
          type="button"
          onClick={onOpenMenu}
          aria-label="Ouvrir le menu de navigation"
          className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-line text-ink hover:bg-lavender lg:hidden"
        >
          <Menu className="h-5 w-5" aria-hidden />
        </button>
        <Link href="/" aria-label="STOKORA — vue d'ensemble" className="shrink-0 lg:hidden">
          <StokoraLogo symbolOnly height={34} />
        </Link>

        <HeaderSearch />

        <div className="ml-auto flex min-h-[46px] shrink-0 items-center gap-2.5">
          {session && (
            <span
              className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-[12.5px] text-ink-2 xl:inline-flex"
              title={`Espace de travail ${session.tenant_id}`}
            >
              <span className="font-bold text-midnight">Espace {session.tenant_id}</span>
              <span aria-hidden className="text-ink-4">·</span>
              <MapPin className="h-3.5 w-3.5 text-ink-3" aria-hidden />
              <span title={session.sites.map(siteLabel).join(", ") || undefined}>{sitesScopeLabel(session.sites)}</span>
            </span>
          )}
          <DataSourceMenu />
          {snapshot && (
            <span className="hidden text-[12px] leading-tight text-ink-3 2xl:block" title={`Snapshot ${snapshot.snapshot_id}`}>
              Publié le
              <br />
              <strong className="font-semibold text-ink-2">{formatIsoDateTimeFr(snapshot.published_at)}</strong>
            </span>
          )}
          {session && session.datasets.length > 1 && (
            <label className="hidden items-center gap-2 text-xs text-ink-3 md:flex">
              <span className="sr-only">Jeu de données</span>
              <select
                value={selectedDataset}
                onChange={(e) => setSelectedDataset(e.target.value)}
                className="field field-select h-9 max-w-[180px] py-0 text-xs"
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

/** Global product search — resolves only against the products the session is authorised to see. */
function HeaderSearch() {
  const router = useRouter();
  const { session, selectedDataset } = useSession();
  const [q, setQ] = useState("");
  const [miss, setMiss] = useState(false);
  const [products, setProducts] = useState<string[]>([]);
  const [listId] = useState(() => `hs-${Math.random().toString(36).slice(2, 8)}`);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    apiClient
      .getFilters(selectedDataset || undefined, ctrl.signal)
      .then((f) => !ctrl.signal.aborted && setProducts(f.products ?? []))
      .catch(() => undefined);
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const v = q.trim().toUpperCase();
    if (!v) return;
    const hit = products.find((p) => p.toUpperCase() === v) ?? products.find((p) => p.toUpperCase().startsWith(v));
    if (!hit) {
      setMiss(true);
      return;
    }
    setMiss(false);
    setQ("");
    router.push(`/stocks?produit=${encodeURIComponent(hit)}`);
  };

  return (
    <form onSubmit={submit} role="search" className="relative hidden min-w-0 max-w-[560px] flex-1 sm:block">
      <label htmlFor="global-search" className="sr-only">
        Rechercher un produit autorisé
      </label>
      <Search className="pointer-events-none absolute left-4 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-ink-4" aria-hidden />
      <input
        id="global-search"
        type="search"
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setMiss(false);
        }}
        list={listId}
        placeholder="Rechercher un SKU ou un produit…"
        autoComplete="off"
        aria-describedby={miss ? "global-search-miss" : undefined}
        className="field h-11 rounded-full border-line bg-surface pl-11 pr-4 text-[13px] font-medium shadow-[var(--stk-shadow-1)] placeholder:text-ink-3"
      />
      <datalist id={listId}>
        {products.slice(0, 200).map((p) => (
          <option key={p} value={p} />
        ))}
      </datalist>
      {miss ? (
        <p id="global-search-miss" role="status" className="absolute left-4 top-[calc(100%+6px)] z-10 rounded-lg border border-line-2 bg-[#091529] px-3 py-1.5 text-xs text-white shadow-lg">
          Aucun produit autorisé ne correspond à « {q.trim()} ».
        </p>
      ) : null}
    </form>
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

  const roles = useMemo(() => (session ? session.roles.map(roleLabel).join(", ") : ""), [session]);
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
        className="flex items-center gap-2.5 rounded-full border border-line bg-surface py-1 pl-1 pr-1 hover:border-line-2 hover:bg-lavender-2 sm:pr-3.5"
      >
        <span aria-hidden className="flex h-9 w-9 items-center justify-center rounded-full bg-indigo text-[12px] font-bold text-white">
          {initials}
        </span>
        <span aria-hidden className="hidden text-left sm:block">
          <span className="block max-w-[120px] truncate text-[12.5px] font-bold leading-tight text-midnight">{session.sub}</span>
          <span className="block text-[11px] leading-tight text-ink-3">{roles}</span>
        </span>
      </button>
      {open && (
        <div
          ref={menuRef}
          id="profile-menu"
          className="absolute right-0 top-[calc(100%+10px)] z-50 w-72 overflow-hidden rounded-[18px] border border-line-2 bg-[#081326]/95 backdrop-blur-xl shadow-[var(--stk-shadow-3)]"
        >
          <div data-menu-item className="border-b border-line bg-lavender-2 px-4 py-3.5">
            <p className="text-sm font-bold text-midnight">{session.sub}</p>
            <p className="mt-0.5 text-xs text-ink-3">
              {roles} · Espace {session.tenant_id}
            </p>
            <p className="mt-1 text-xs text-ink-3">Sites : {session.sites.length ? session.sites.map(siteLabel).join(", ") : "tous les sites de l’espace"}</p>
          </div>
          <div className="p-1.5">
            <Link
              data-menu-item
              href="/parametres"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium text-ink-2 hover:bg-lavender hover:text-indigo-strong"
            >
              <Settings className="h-4 w-4 text-ink-3" aria-hidden />
              Profil et paramètres
            </Link>
            <button
              data-menu-item
              type="button"
              onClick={() => {
                setOpen(false);
                void logout();
              }}
              className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium text-critical-ink hover:bg-critical-soft"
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
