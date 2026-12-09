"use client";

import React, { useId, useRef, useState } from "react";
import { ChevronDown, Database, FlaskConical } from "lucide-react";
import { formatIsoDateTimeFr } from "@/lib/format";
import { siteLabel } from "@/lib/labels";
import { DUR, EASE, gsap, prefersReducedMotion } from "@/lib/motion";
import { useWorkspace } from "@/components/WorkspaceContext";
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
    <div data-reveal className={cx("rounded-[14px] border border-line bg-surface", className)}>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5 text-[12.5px]">
        {provenance.is_simulated ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender px-2.5 py-1 font-semibold text-indigo-strong">
            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
            Données simulées
          </span>
        ) : null}
        {businessDate ? (
          <span className="text-ink-3">
            Date métier <strong className="font-semibold text-ink">{businessDate}</strong>
          </span>
        ) : null}
        <span className="text-ink-3">
          Publication{" "}
          <strong className="font-semibold text-ink">{snapshot ? formatIsoDateTimeFr(snapshot.published_at) : "—"}</strong>
        </span>
        <span className="text-ink-3">
          Périmètre <strong className="font-semibold text-ink">{scope ?? `Tenant ${provenance.tenant_id ?? "—"} · tous les sites autorisés`}</strong>
        </span>
        <button
          type="button"
          onClick={toggle}
          aria-expanded={open}
          aria-controls={id}
          className="ml-auto inline-flex items-center gap-1 rounded-md px-1.5 py-1 font-semibold text-ink-3 hover:bg-sunken hover:text-ink"
        >
          <Database className="h-3.5 w-3.5" aria-hidden="true" />
          Détails techniques
          <ChevronDown className={cx("h-3.5 w-3.5 transition-transform duration-200", open && "rotate-180")} aria-hidden="true" />
        </button>
      </div>
      {open ? (
        <div ref={detailsRef} id={id} className="border-t border-line px-4 py-3">
          <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2 xl:grid-cols-3">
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

export function scopeLabel(tenant: string | undefined, site: string, extra?: string): string {
  const parts = [`Tenant ${tenant ?? "—"}`, site ? siteLabel(site) : "tous les sites autorisés"];
  if (extra) parts.push(extra);
  return parts.join(" · ");
}
