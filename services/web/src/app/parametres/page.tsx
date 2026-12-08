"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, Database, LogOut, ShieldCheck, XCircle } from "lucide-react";
import { apiClient } from "@/lib/api-client";
import { formatIsoDateTimeFr, shortHash } from "@/lib/format";
import type { HealthResponse, SnapshotMeta } from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { MotionSection } from "@/components/MotionSection";

export default function ParametresPage() {
  const { session, selectedDataset, logout } = useSession();
  const [snapshot, setSnapshot] = useState<SnapshotMeta | null>(null);
  const [live, setLive] = useState<HealthResponse | null>(null);
  const [ready, setReady] = useState<HealthResponse | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    Promise.allSettled([
      apiClient.getCurrentSnapshot(selectedDataset || undefined, ctrl.signal),
      apiClient.getHealthLive(ctrl.signal),
      apiClient.getHealthReady(ctrl.signal),
    ]).then(([snapRes, liveRes, readyRes]) => {
      if (snapRes.status === "fulfilled") setSnapshot(snapRes.value);
      else setApiError("Snapshot Gold indisponible.");
      if (liveRes.status === "fulfilled") setLive(liveRes.value);
      if (readyRes.status === "fulfilled") setReady(readyRes.value);
    });
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  return (
    <MotionSection className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-blue)]">
          Session & gouvernance
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
          Profil et paramètres
        </h1>
        <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
          Périmètre d&apos;autorisation actif, provenance du snapshot Gold et état des sondes API.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section data-animate="item" className="stokora-card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-[var(--stokora-blue)]" aria-hidden="true" />
            <h2 className="text-base font-semibold text-[var(--stokora-navy)]">Identité & périmètre serveur</h2>
          </div>
          {session ? (
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Utilisateur</dt>
                <dd className="mt-1 font-semibold text-[var(--stokora-navy)]">{session.sub}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Tenant autorisé</dt>
                <dd className="mt-1 font-semibold text-[var(--stokora-navy)]">{session.tenant_id}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Rôles RBAC</dt>
                <dd className="mt-1 font-medium text-[var(--stokora-text)]">{session.roles.join(", ")}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Sites ABAC</dt>
                <dd className="mt-1 font-medium text-[var(--stokora-text)]">
                  {session.sites.length > 0 ? session.sites.join(", ") : "Tous les sites du tenant"}
                </dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3 sm:col-span-2">
                <dt className="text-[var(--stokora-text-muted)]">Mode d&apos;authentification</dt>
                <dd className="mt-1 font-medium text-[var(--stokora-text)]">
                  Démonstration isolée (cookie <code className="font-mono">HttpOnly</code> signé HS256 côté serveur) — expire le{" "}
                  {formatIsoDateTimeFr(new Date(session.exp * 1000).toISOString())}
                </dd>
              </div>
            </dl>
          ) : null}

          <button
            type="button"
            onClick={() => void logout()}
            className="inline-flex items-center gap-2 rounded-xl border border-[var(--stokora-border-strong)] bg-white px-4 py-2 text-xs font-semibold text-[var(--stokora-text)] hover:bg-[var(--stokora-surface-subtle)]"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Fermer la session et vider le cache client
          </button>
        </section>

        <section data-animate="item" className="stokora-card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Database className="h-5 w-5 text-[var(--stokora-violet)]" aria-hidden="true" />
            <h2 className="text-base font-semibold text-[var(--stokora-navy)]">Snapshot Gold & santé API</h2>
          </div>

          <div className="flex flex-wrap gap-3 text-xs">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--stokora-surface)] px-3 py-1.5 font-medium">
              {live?.status === "ok" ? (
                <CheckCircle2 className="h-3.5 w-3.5 text-[var(--stokora-success)]" />
              ) : (
                <XCircle className="h-3.5 w-3.5 text-[var(--stokora-danger)]" />
              )}
              /health/live : {live?.status ?? "indisponible"}
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--stokora-surface)] px-3 py-1.5 font-medium">
              {ready?.status === "ready" ? (
                <CheckCircle2 className="h-3.5 w-3.5 text-[var(--stokora-success)]" />
              ) : (
                <XCircle className="h-3.5 w-3.5 text-[var(--stokora-danger)]" />
              )}
              /health/ready : {ready?.status ?? "indisponible"}
            </span>
          </div>

          {apiError ? (
            <p className="text-xs text-[var(--stokora-danger)]">{apiError}</p>
          ) : snapshot ? (
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3 sm:col-span-2">
                <dt className="text-[var(--stokora-text-muted)]">Jeu de données actif</dt>
                <dd className="mt-1 font-mono text-[11px] font-semibold text-[var(--stokora-navy)]">{snapshot.dataset}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Snapshot ID</dt>
                <dd className="mt-1 font-mono text-[11px]">{shortHash(snapshot.snapshot_id, 16)}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Publish Attempt ID</dt>
                <dd className="mt-1 font-mono text-[11px]">{shortHash(snapshot.publish_attempt_id, 16)}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Version KPI</dt>
                <dd className="mt-1 font-medium">{snapshot.kpi_version}</dd>
              </div>
              <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                <dt className="text-[var(--stokora-text-muted)]">Publié le</dt>
                <dd className="mt-1 font-medium">{formatIsoDateTimeFr(snapshot.published_at)}</dd>
              </div>
            </dl>
          ) : (
            <p className="text-xs text-[var(--stokora-text-muted)]">Chargement des métadonnées du snapshot…</p>
          )}
        </section>
      </div>
    </MotionSection>
  );
}
