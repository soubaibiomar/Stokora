"use client";

import React from "react";
import { AlertCircle, Database, Info, RefreshCw, ShieldAlert } from "lucide-react";
import { shortHash } from "@/lib/format";
import type { ProvenanceEnvelope } from "@/lib/types";

export function ProvenanceBar({ provenance }: { provenance: ProvenanceEnvelope | null }) {
  if (!provenance) return null;
  return (
    <div
      role="status"
      aria-label="Provenance du snapshot analytique"
      className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl border border-[var(--stokora-border)] bg-white px-4 py-2.5 text-xs text-[var(--stokora-text-muted)]"
    >
      <span className="inline-flex items-center gap-1.5 font-medium text-[var(--stokora-navy)]">
        <Database className="h-3.5 w-3.5 text-[var(--stokora-blue)]" aria-hidden="true" />
        Snapshot <code className="rounded bg-[var(--stokora-surface-subtle)] px-1.5 py-0.5 font-mono text-[11px]">{shortHash(provenance.snapshot_id)}</code>
      </span>
      <span>
        Tenant : <strong className="text-[var(--stokora-text)]">{provenance.tenant_id}</strong>
      </span>
      <span>
        Jeu : <strong className="text-[var(--stokora-text)]">{provenance.dataset}</strong>
      </span>
      <span>
        KPI : <code className="font-mono text-[11px]">{provenance.kpi_version}</code>
      </span>
      <span>Unité : {provenance.unit}</span>
      {provenance.is_simulated ? (
        <span className="inline-flex items-center rounded-full bg-[var(--stokora-warning-soft)] px-2.5 py-0.5 font-medium text-[#9A5B06]">
          Données synthétiques (simulées)
        </span>
      ) : null}
    </div>
  );
}

export function SkeletonGrid({ count = 4 }: { count?: number }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true" aria-label="Chargement des indicateurs">
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="stokora-card h-28 animate-pulse p-5">
          <div className="h-3 w-28 rounded bg-[var(--stokora-surface-subtle)]" />
          <div className="mt-4 h-7 w-36 rounded bg-[var(--stokora-surface-subtle)]" />
          <div className="mt-3 h-2.5 w-24 rounded bg-[var(--stokora-surface-subtle)]" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonPanel({ heightClass = "h-64" }: { heightClass?: string }) {
  return (
    <div className={`stokora-card ${heightClass} animate-pulse p-5`} aria-busy="true" aria-label="Chargement des données">
      <div className="h-4 w-48 rounded bg-[var(--stokora-surface-subtle)]" />
      <div className="mt-4 h-[75%] w-full rounded-lg bg-[var(--stokora-surface-subtle)]" />
    </div>
  );
}

export function ErrorBanner({
  status,
  message,
  onRetry,
}: {
  status?: number;
  message: string;
  onRetry?: () => void;
}) {
  const isAuth = status === 401 || status === 403;
  const Icon = isAuth ? ShieldAlert : AlertCircle;
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-xl border border-[#F5C2C7] bg-[var(--stokora-danger-soft)] p-4 text-sm text-[#842029] sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 h-5 w-5 shrink-0 text-[var(--stokora-danger)]" aria-hidden="true" />
        <div>
          <p className="font-semibold">
            {status === 503
              ? "Service analytique ou snapshot indisponible"
              : status === 504
                ? "Délai d'attente dépassé"
                : status === 403
                  ? "Accès refusé pour ce périmètre"
                  : status === 401
                    ? "Session non authentifiée ou expirée"
                    : "Impossible de charger les données analytiques"}
          </p>
          <p className="mt-0.5 text-xs opacity-90">{message}</p>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center justify-center gap-1.5 self-start rounded-lg border border-[#D93848]/30 bg-white px-3 py-1.5 text-xs font-medium text-[#842029] hover:bg-[#FFF5F5] sm:self-center"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Réessayer
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="stokora-card flex flex-col items-center justify-center px-6 py-12 text-center">
      <Info className="h-7 w-7 text-[var(--stokora-text-muted)]" aria-hidden="true" />
      <h3 className="mt-3 text-sm font-semibold text-[var(--stokora-text)]">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-[var(--stokora-text-muted)]">{description}</p>
    </div>
  );
}
