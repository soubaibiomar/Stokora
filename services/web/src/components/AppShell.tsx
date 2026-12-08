"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import {
  AlertTriangle,
  BarChart3,
  CalendarRange,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  Package,
  Settings,
  ShoppingCart,
  TrendingUp,
  X,
} from "lucide-react";
import { useSession } from "./SessionContext";
import { prefersReducedMotion } from "./MotionSection";

gsap.registerPlugin(useGSAP);

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: string;
  future?: boolean;
}

const PRIMARY_NAV: NavItem[] = [
  { href: "/", label: "Vue d'ensemble", icon: LayoutDashboard },
  { href: "/stocks", label: "Gestion des stocks", icon: Package },
  { href: "/ruptures-surstocks", label: "Ruptures et surstocks", icon: AlertTriangle },
  { href: "/ventes", label: "Analyse des ventes", icon: BarChart3 },
  { href: "/saisonnalite-evenements", label: "Saisonnalité & événements", icon: CalendarRange },
  { href: "/parametres", label: "Profil et paramètres", icon: Settings },
];

const FUTURE_NAV: NavItem[] = [
  { href: "/previsions", label: "Prévisions (P01/P02)", icon: TrendingUp, badge: "Bientôt", future: true },
  { href: "/reapprovisionnement", label: "Réapprovisionnement (D01)", icon: ShoppingCart, badge: "Bientôt", future: true },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { session, selectedDataset, setSelectedDataset, logout } = useSession();
  const [mobileOpen, setMobileOpen] = useState(false);
  const drawerRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      if (!mobileOpen || !drawerRef.current || !backdropRef.current) return;
      if (prefersReducedMotion()) {
        gsap.set(drawerRef.current, { xPercent: 0 });
        gsap.set(backdropRef.current, { opacity: 1 });
        return;
      }
      gsap.fromTo(backdropRef.current, { opacity: 0 }, { opacity: 1, duration: 0.2 });
      gsap.fromTo(
        drawerRef.current,
        { xPercent: -100 },
        { xPercent: 0, duration: 0.24, ease: "power2.out", clearProps: "transform" }
      );
    },
    { dependencies: [mobileOpen] }
  );

  if (pathname === "/connexion") {
    return <>{children}</>;
  }

  const renderLinks = (onNavigate?: () => void) => (
    <div className="flex flex-1 flex-col justify-between overflow-y-auto px-3 py-4">
      <div className="space-y-6">
        <nav aria-label="Navigation principale" className="space-y-1">
          <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--stokora-text-muted)]">
            Analytique A01 & A02
          </p>
          {PRIMARY_NAV.map((item) => {
            const active = pathname === item.href;
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                  active
                    ? "bg-[var(--stokora-navy)] text-white shadow-xs"
                    : "text-[var(--stokora-text)] hover:bg-[var(--stokora-surface-subtle)]"
                }`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 ${active ? "text-[var(--stokora-sky)]" : "text-[var(--stokora-text-muted)]"}`}
                  aria-hidden="true"
                />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <nav aria-label="Modules futurs non implémentés" className="space-y-1">
          <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--stokora-text-muted)]">
            Modules à venir
          </p>
          {FUTURE_NAV.map((item) => {
            const active = pathname === item.href;
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={`flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs font-medium transition-colors ${
                  active
                    ? "bg-[var(--stokora-surface-subtle)] text-[var(--stokora-navy)]"
                    : "text-[var(--stokora-text-muted)] hover:bg-[var(--stokora-surface-subtle)]"
                }`}
              >
                <span className="flex items-center gap-2.5 truncate">
                  <Icon className="h-4 w-4 shrink-0 opacity-70" aria-hidden="true" />
                  <span className="truncate">{item.label}</span>
                </span>
                <span className="inline-flex items-center gap-1 rounded-full border border-[var(--stokora-border)] bg-white px-2 py-0.5 text-[10px] font-medium text-[var(--stokora-text-muted)]">
                  <Lock className="h-2.5 w-2.5" aria-hidden="true" />
                  {item.badge}
                </span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="mt-6 border-t border-[var(--stokora-border)] pt-4">
        {session ? (
          <div className="mb-3 rounded-xl bg-[var(--stokora-surface)] px-3 py-2.5 text-xs">
            <p className="truncate font-semibold text-[var(--stokora-navy)]">{session.sub}</p>
            <p className="mt-0.5 text-[11px] text-[var(--stokora-text-muted)]">
              Tenant : <strong>{session.tenant_id}</strong> · {session.roles.join(", ")}
            </p>
          </div>
        ) : null}
        <button
          type="button"
          onClick={() => {
            onNavigate?.();
            void logout();
          }}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)] hover:bg-[var(--stokora-surface-subtle)]"
        >
          <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
          Déconnexion
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen w-full bg-[var(--stokora-surface)]">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-[var(--stokora-border)] bg-white lg:flex">
        <div className="flex h-16 items-center border-b border-[var(--stokora-border)] px-5">
          <Link href="/" className="flex items-center gap-2 focus-visible:rounded-lg">
            <img
              src="/brand/stokora-logo-transparent-fidele.png"
              alt="STOKORA — Inventory Intelligence Platform"
              className="h-9 w-auto object-contain"
            />
          </Link>
        </div>
        {renderLinks()}
      </aside>

      {/* Mobile Drawer & Backdrop (mounted only when open for clean focus/a11y + GSAP reveal) */}
      {mobileOpen ? (
        <>
          <div
            ref={backdropRef}
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
            className="fixed inset-0 z-40 bg-[#0B153B]/40 lg:hidden"
          />
          <div
            ref={drawerRef}
            role="dialog"
            aria-modal="true"
            aria-label="Menu de navigation"
            className="fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] flex-col border-r border-[var(--stokora-border)] bg-white shadow-xl lg:hidden"
          >
            <div className="flex h-16 items-center justify-between border-b border-[var(--stokora-border)] px-4">
              <img
                src="/brand/stokora-logo-transparent-fidele.png"
                alt="STOKORA"
                className="h-8 w-auto object-contain"
              />
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Fermer le menu"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[var(--stokora-text)] hover:bg-[var(--stokora-surface-subtle)]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderLinks(() => setMobileOpen(false))}
          </div>
        </>
      ) : null}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-[var(--stokora-border)] bg-white/95 px-4 backdrop-blur-xs sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Ouvrir le menu de navigation"
              className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--stokora-border)] bg-white text-[var(--stokora-text)] lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <img
              src="/brand/stokora-logo-transparent-fidele.png"
              alt="STOKORA"
              className="h-7 w-auto object-contain lg:hidden"
            />
            <span className="hidden rounded-full bg-[var(--stokora-surface-subtle)] px-3 py-1 text-xs font-medium text-[var(--stokora-navy)] sm:inline-flex">
              Mode démonstration isolé · Synthétique
            </span>
          </div>

          <div className="flex items-center gap-3">
            {session && session.datasets.length > 1 ? (
              <label className="flex items-center gap-2 text-xs text-[var(--stokora-text-muted)]">
                <span className="hidden md:inline">Jeu de données :</span>
                <select
                  aria-label="Sélectionner le jeu de données"
                  value={selectedDataset}
                  onChange={(e) => setSelectedDataset(e.target.value)}
                  className="max-w-[200px] truncate rounded-lg border border-[var(--stokora-border)] bg-white px-2.5 py-1.5 text-xs font-medium text-[var(--stokora-text)]"
                >
                  {session.datasets.map((ds) => (
                    <option key={ds} value={ds}>
                      {ds.replace("simulator:sim-spec-v1-", "")}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
