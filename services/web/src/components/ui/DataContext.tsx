"use client";

import React, { useId, useRef, useState } from "react";
import { ChevronDown, Database, FlaskConical } from "lucide-react";
import { formatIsoDateTimeFr } from "@/lib/format";
import { allSitesLabel, siteLabel } from "@/lib/labels";
import { DUR, EASE, gsap, prefersReducedMotion } from "@/lib/motion";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import type { SessionInfo } from "@/lib/types";
import { cx } from "./primitives";

export interface ProvenanceLike {
  dataset?: string;
  tenant_id?: string;
  snapshot_id?: string;
  publish_attempt_id?: string;
  kpi_version?: string;
  is_simulated?: boolean;
  unit?: string;
  cache_hit?: boolean;
}

/**
 * Progressive-disclosure provenance strip.
 * Always visible: simulated-data disclosure, business period/date, last publication, active scope.
 * On demand: snapshot / dataset / KPI version / publication identity / model identity.
 */
export function DataContext({
  provenance,
  scope,
  businessDate,
  extra,
  className,
}: {
  provenance: ProvenanceLike | null | undefined;
  scope?: string;
  businessDate?: string;
  extra?: Array<{ k: string; v: string }>;
  className?: string;
}) {
  const { session } = useSession();
  const { snapshot } = useWorkspace();
  const [open, setOpen] = useState(false);
  const detailsRef = useRef<HTMLDivElement>(null);
  const id = useId();

  const toggle = () => {
    const next = !open;
    setOpen(next);
    requestAnimationFrame(() => {
      const el = detailsRef.current;
      if (!el || !next || prefersReducedMotion()) return;
      gsap.fromTo(el, { opacity: 0, y: -6 }, { opacity: 1, y: 0, duration: DUR.component, ease: EASE.out, clearProps: "transform,opacity" });
    });
  };

  // While the payload is loading (undefined), hold the strip's footprint so the page does not shift when it arrives.
  if (provenance === undefined) return <div aria-hidden className={cx("h-[57px] rounded-[18px] border border-line bg-surface/60", className)} />;
  if (!provenance) return null;
  const technical: Array<{ k: string; v: string }> = [
    { k: "Snapshot", v: provenance.snapshot_id ?? "—" },
    { k: "Jeu de données", v: provenance.dataset ?? "—" },
    { k: "Version KPI", v: provenance.kpi_version ?? "—" },
    { k: "Publication", v: provenance.publish_attempt_id ?? "—" },
    { k: "Tenant", v: provenance.tenant_id ?? "—" },
    { k: "Unité de mesure API", v: provenance.unit === "each" ? "unité (each)" : provenance.unit ?? "—" },
    ...(extra ?? []),
  ];

  return (
    <div data-reveal className={cx("panel-quiet rounded-[18px]", className)}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5 text-[12.5px]">
        {provenance.is_simulated ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender px-2.5 py-1 text-[11.5px] font-bold text-indigo-strong">
            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
            Données simulées
          </span>
        ) : null}
        <span className="min-w-0 truncate text-ink-3">
          Périmètre <strong className="font-semibold text-ink">{scope ?? scopeLabel(session, "")}</strong>
        </span>
        <button
          type="button"
          onClick={toggle}
          aria-expanded={open}
          aria-controls={id}
          className="ml-auto inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2.5 py-1 font-semibold text-ink-3 hover:bg-lavender hover:text-indigo-strong"
        >
          <Database className="h-3.5 w-3.5" aria-hidden="true" />
          Provenance des données
          <ChevronDown className={cx("h-3.5 w-3.5 transition-transform duration-200", open && "rotate-180")} aria-hidden="true" />
        </button>
      </div>
      {open ? (
        <div ref={detailsRef} id={id} className="border-t border-line px-4 py-3.5">
          <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
            {businessDate ? (
              <div className="min-w-0">
                <dt className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-3">Date métier simulée</dt>
                <dd className="mt-0.5 text-[12.5px] font-semibold text-ink">{businessDate}</dd>
              </div>
            ) : null}
            <div className="min-w-0">
              <dt className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-3">Publication</dt>
              <dd className="mt-0.5 text-[12.5px] font-semibold text-ink">{snapshot ? formatIsoDateTimeFr(snapshot.published_at) : "—"}</dd>
            </div>
            {technical.map((t) => (
              <div key={t.k} className="min-w-0">
                <dt className="text-[11px] font-semibold uppercase tracking-[0.06em] text-ink-3">{t.k}</dt>
                <dd className="mt-0.5 break-all font-mono text-[11.5px] text-ink-2">{t.v}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
    </div>
  );
}

export function scopeLabel(session: Pick<SessionInfo, "tenant_id" | "sites"> | null | undefined, site: string, extra?: string): string {
  const parts = [`Tenant ${session?.tenant_id ?? "—"}`, site ? siteLabel(site) : allSitesLabel(session?.sites, "tous les sites autorisés")];
  if (extra) parts.push(extra);
  return parts.join(" · ");
}
