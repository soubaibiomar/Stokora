"use client";

import React, { useEffect, useState } from "react";
import { Activity, Building2, Check, Database, KeyRound, LogOut, Minus, User } from "lucide-react";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import { Button, KeyValue, PageHeader, Panel, StatusPill } from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatBusinessDate, formatIsoDateTimeFr } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { describeSites, roleLabel } from "@/lib/labels";
import { describeGrant } from "@/lib/scope";

const SECTIONS = [
  { id: "profil", label: "Profil", icon: User },
  { id: "espace", label: "Espace de travail", icon: Building2 },
  { id: "roles", label: "Rôles et autorisations", icon: KeyRound },
  { id: "session", label: "Session", icon: LogOut },
  { id: "donnees", label: "Données et provenance", icon: Database },
  { id: "plateforme", label: "État de la plateforme", icon: Activity },
] as const;

export default function SettingsPage() {
  const { session, logout } = useSession();
  const { snapshot, forecastMeta, businessDate } = useWorkspace();
  const live = useApi((s) => apiClient.getHealthLive(s), [], !!session);
  const ready = useApi((s) => apiClient.getHealthReady(s), [], !!session);
  const scope = usePageReveal(!!session);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(t);
  }, []);

  if (!session) return null;
  const isApprover = session.roles.some((r) => r === "approver" || r === "admin");
  const expMs = session.exp * 1000;
  const minutesLeft = Math.max(0, Math.round((expMs - now) / 60000));

  const perms = [
    { label: "Consulter stocks, ventes, événements et prévisions", ok: true },
    { label: "Consulter les décisions et leur journal d'audit", ok: true },
    { label: "Approuver ou rejeter une recommandation", ok: isApprover, note: isApprover ? undefined : "Rôle Approbateur requis" },
    { label: "Accéder aux données d'un autre espace", ok: false, note: "Toujours refusé" },
  ];

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader eyebrow="COMPTE ET ESPACE DE TRAVAIL" title="Profil et paramètres" description="Votre profil, votre périmètre d'accès, votre session et l'état des données servies." />

      <div className="grid items-start gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <nav aria-label="Sections des paramètres" className="lg:sticky lg:top-[84px]">
          <ul className="flex gap-1 overflow-x-auto lg:flex-col">
            {SECTIONS.map(({ id, label, icon: Icon }) => (
              <li key={id} className="shrink-0">
                <a href={`#${id}`} className="flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13px] font-semibold text-ink-2 hover:bg-surface hover:text-ink">
                  <Icon className="h-4 w-4 text-ink-3" aria-hidden />
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="space-y-5">
          <Panel id="profil" title="Profil" className="scroll-mt-24">
            <div className="flex items-center gap-4">
              <span aria-hidden className="flex h-14 w-14 items-center justify-center rounded-full bg-indigo text-lg font-bold text-white">
                {session.sub.slice(0, 2).toUpperCase()}
              </span>
              <div>
                <p className="text-lg font-bold text-midnight">{session.sub}</p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {session.roles.map((r) => (
                    <StatusPill key={r} tone="brand">
                      {roleLabel(r)}
                    </StatusPill>
                  ))}
                </div>
              </div>
            </div>
          </Panel>

          <Panel id="espace" title="Espace de travail" className="scroll-mt-24">
            <KeyValue
              items={[
                { k: "Espace (tenant)", v: session.tenant_id },
                { k: "Sites autorisés", v: describeSites(session.sites) },
                { k: "Jeux de données autorisés", v: describeGrant(session.datasets, { all: "Tous les jeux de données de l'espace", none: "Aucun jeu de données" }), mono: true },
                { k: "Date métier simulée", v: businessDate ? formatBusinessDate(businessDate) : "—" },
              ]}
            />
          </Panel>

          <Panel id="roles" title="Rôles et autorisations" subtitle="Rappel de ce que votre rôle permet ; chaque requête est de nouveau vérifiée côté serveur." className="scroll-mt-24">
            <ul className="divide-y divide-line">
              {perms.map((p) => (
                <li key={p.label} className="flex items-center justify-between gap-4 py-2.5">
                  <span className="text-sm text-ink-2">{p.label}</span>
                  <span className="flex shrink-0 items-center gap-2">
                    {p.note && <span className="text-xs text-ink-3">{p.note}</span>}
                    <span
                      className={p.ok ? "flex h-6 w-6 items-center justify-center rounded-full bg-healthy-soft text-healthy-ink" : "flex h-6 w-6 items-center justify-center rounded-full bg-sunken text-ink-3"}
                      aria-label={p.ok ? "Autorisé" : "Non autorisé"}
                      role="img"
                    >
                      {p.ok ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Minus className="h-3.5 w-3.5" aria-hidden />}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel id="session" title="Session" className="scroll-mt-24">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <KeyValue
                items={[
                  { k: "Mode d'authentification", v: "Démonstration isolée (cookie HttpOnly signé)" },
                  { k: "Expiration", v: `${formatIsoDateTimeFr(new Date(expMs).toISOString())} · dans ${minutesLeft} min` },
                ]}
              />
              <Button variant="danger" onClick={() => void logout()}>
                <LogOut className="h-4 w-4" aria-hidden /> Se déconnecter
              </Button>
            </div>
          </Panel>

          <Panel id="donnees" title="Données et provenance" subtitle="Toutes les données de cet environnement sont simulées." className="scroll-mt-24">
            <KeyValue
              items={[
                { k: "Snapshot publié", v: snapshot?.snapshot_id ?? "—", mono: true },
                { k: "Publié le", v: snapshot ? formatIsoDateTimeFr(snapshot.published_at) : "—" },
                { k: "Jeu de données", v: snapshot?.dataset ?? "—", mono: true },
                { k: "Version des KPI", v: snapshot?.kpi_version ?? "—" },
                { k: "Mode de traitement", v: snapshot?.processing_mode ?? "—" },
                { k: "Données simulées", v: snapshot ? (snapshot.is_simulated ? "Oui" : "Non") : "—" },
                { k: "Snapshot des prévisions", v: forecastMeta?.snapshot_id ?? "—", mono: true },
                { k: "Cible P01", v: forecastMeta?.forecast_target_type === "observed_fulfilled_sales" ? "Ventes observées servies" : forecastMeta?.forecast_target_type ?? "—" },
              ]}
            />
          </Panel>

          <Panel id="plateforme" title="État de la plateforme" subtitle="Sondes du service analytique, interrogées à l'ouverture de la page." className="scroll-mt-24">
            <div className="grid gap-4 sm:grid-cols-2">
              <Probe label="Service actif" ok={live.data ? live.data.status === "ok" || live.data.status === "alive" : null} detail={live.data?.status ?? live.error?.message} />
              <Probe
                label="Prêt à servir"
                ok={ready.data ? ready.data.snapshot_ready === true : ready.error ? false : null}
                detail={ready.data ? (ready.data.snapshot_ready ? "Snapshot disponible" : "Snapshot non prêt") : ready.error?.message}
              />
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}

function Probe({ label, ok, detail }: { label: string; ok: boolean | null; detail?: string }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-[12px] border border-line p-4">
      <div>
        <p className="text-sm font-semibold text-ink">{label}</p>
        {detail && <p className="mt-0.5 text-xs text-ink-3">{detail}</p>}
      </div>
      <StatusPill tone={ok === null ? "neutral" : ok ? "healthy" : "critical"}>{ok === null ? "Vérification…" : ok ? "Opérationnel" : "Indisponible"}</StatusPill>
    </div>
  );
}
