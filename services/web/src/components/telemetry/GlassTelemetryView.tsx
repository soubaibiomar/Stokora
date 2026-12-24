"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Database,
  GitBranch,
  Layers,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import { useSession } from "@/components/SessionContext";
import { apiClient } from "@/lib/api-client";
import { formatCompact, formatIsoDateTimeFr, formatRatePct } from "@/lib/format";
import { describeDatabase, describeDegraded, describeProjection, UNKNOWN_COMPONENTS, type PipelineState, type ReadinessComponents } from "@/lib/telemetry";
import type { DashboardOverviewResponse, StockRiskRow } from "@/lib/types";
import { LineageDrawer, type LineageStage } from "./LineageDrawer";

interface TelemetryStatusPayload {
  checkedAt: string;
  apiConfigured: boolean;
  apiLive: { reachable: boolean; status: number | null; latencyMs: number | null; error: string | null };
  apiReady: { reachable: boolean; status: number | null; latencyMs: number | null; error: string | null };
  components: ReadinessComponents;
  pipelineState: PipelineState;
  projection: {
    table: string;
    script: string;
    codePatched: boolean;
    liveRowCount: number | null;
    note: string;
  };
  provenance: Array<{ id: string; label: string; detail: string; tone: "cyan" | "teal" | "slate" }>;
}

const DEFAULT_PROVENANCE = [
  { id: "synthetic", label: "SYNTHETIC", detail: "14/14 exigences · 9/9 scénarios (49a8a5d)", tone: "cyan" as const },
  { id: "frn", label: "FRN A500 TRAIN-ONLY", detail: "177 002 lignes · 85,271 s (non éval)", tone: "teal" as const },
  { id: "m5", label: "M5 PREFLIGHT", detail: "30 490 séries · 68,2% zéros · 87,88 s", tone: "slate" as const },
];

export function GlassTelemetryView() {
  const { session, selectedDataset } = useSession();
  const [status, setStatus] = useState<TelemetryStatusPayload | null>(null);
  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [dataError, setDataError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [severityFilter, setSeverityFilter] = useState<"all" | "stockout" | "overstock">("all");
  const [search, setSearch] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const drawerTriggerRef = useRef<HTMLButtonElement>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setDataError(null);
    try {
      const res = await fetch("/api/telemetry/status", { cache: "no-store" });
      if (res.ok) {
        const json = (await res.json()) as TelemetryStatusPayload;
        setStatus(json);
        // Analytics read the Delta snapshot only: they stay available while PostgreSQL is down.
        if (json.components.snapshot === "ready" && session) {
          try {
            const ov = await apiClient.getDashboardOverview({ dataset: selectedDataset || undefined });
            setOverview(ov);
          } catch (err) {
            setOverview(null);
            setDataError(err instanceof Error ? err.message : "Lecture analytique indisponible.");
          }
        } else {
          setOverview(null);
        }
      } else {
        setStatus(null);
        setDataError(`Sonde /api/telemetry/status HTTP ${res.status}`);
      }
    } catch (err) {
      setStatus(null);
      setDataError(err instanceof Error ? err.message : "Sonde inaccessible");
    } finally {
      setLoading(false);
    }
  }, [session, selectedDataset]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const lineageStages: LineageStage[] = useMemo(() => {
    const components = status?.components ?? UNKNOWN_COMPONENTS;
    const apiOnline = Boolean(status?.apiLive.reachable);
    const db = apiOnline ? describeDatabase(components.database) : ({ status: "offline", label: "API hors ligne" } as const);
    const snapshotReady = components.snapshot === "ready";
    return [
      {
        id: "pg",
        title: "PostgreSQL Opérationnel",
        tech: "WAL · pgoutput · slot persistant",
        sourcePath: "infra/db/migrations/001_operational.sql & 002_cdc.sh",
        contract: "Source transactionnelle des ventes (operational.sales_events) et des décisions (step09.decisions).",
        status: db.status,
        statusLabel: db.label,
        icon: "db",
      },
      {
        id: "debezium",
        title: "Debezium / Kafka Connect",
        tech: "PostgresConnector · errors.tolerance=none",
        sourcePath: "infra/kafka/connectors/sales.json",
        contract: "Capture des insertions, mises à jour et suppressions, avec tombstones. Mot de passe monté via fichier secret (aucun secret en clair).",
        status: "historical",
        statusLabel: "Non sondé (profil CDC)",
        icon: "cdc",
      },
      {
        id: "kafka",
        title: "Apache Kafka",
        tech: "Topic stokora.operational.sales_events",
        sourcePath: "scripts/smoke_cdc.py",
        contract: "Disponibilité validée uniquement quand le WAL sender est en mode streaming et l'offset de fin Kafka est joignable.",
        status: "historical",
        statusLabel: "Non sondé (profil CDC)",
        icon: "kafka",
      },
      {
        id: "spark",
        title: "Spark Structured Streaming",
        tech: "availableNow · failOnDataLoss=true",
        sourcePath: "pipelines/streaming/consume_cdc.py",
        contract: "Verrou exclusif flock, liaison d'incarnation Kafka, 1 000 offsets maximum par déclenchement, pools bornés à 16 threads.",
        status: "historical",
        statusLabel: "Non sondé (on-demand)",
        icon: "spark",
      },
      {
        id: "delta",
        title: "Delta Lake (Bronze / Silver / Gold)",
        tech: "ACID · Quarantaine · Manifests",
        sourcePath: "pipelines/gold/publish.py & pipelines/reporting/project_to_postgres.py",
        contract: "Snapshots versionnés + projection atomique vers le schéma reporting, décisions D01 comprises.",
        status: snapshotReady ? "online" : "offline",
        statusLabel: snapshotReady ? "Snapshot prêt" : "Hors ligne",
        icon: "delta",
      },
    ];
  }, [status]);

  const combinedRows: StockRiskRow[] = useMemo(() => {
    if (!overview) return [];
    const seen = new Set<string>();
    const merged: StockRiskRow[] = [];
    for (const r of [...overview.top_stockout_products, ...overview.top_overstock_products]) {
      const key = `${r.site_id}|${r.product_id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      merged.push(r);
    }
    return merged;
  }, [overview]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toUpperCase();
    return combinedRows.filter((item) => {
      if (severityFilter === "stockout" && item.stockout_days <= 0) return false;
      if (severityFilter === "overstock" && item.overstock_days <= 0) return false;
      if (!q) return true;
      return (
        item.product_id.toUpperCase().includes(q) ||
        item.site_id.toUpperCase().includes(q) ||
        item.category_id.toUpperCase().includes(q)
      );
    });
  }, [combinedRows, severityFilter, search]);

  const pipelineState = status?.pipelineState ?? "offline";
  const badges = status?.provenance ?? DEFAULT_PROVENANCE;

  return (
    <section aria-label="Console télémétrique Glass UI" className="space-y-5">
      {/* Top translucent operational bar */}
      <header className="stk-glass-card flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-300/35 bg-cyan-400/12 px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-[0.14em] text-cyan-200">
              <Activity className="h-3.5 w-3.5" aria-hidden />
              Glass UI · Telemetry
            </span>
            {session && (
              <span className="stk-glass-pill rounded-full px-2.5 py-0.5 font-mono text-[11px] font-semibold text-teal-100">
                tenant_id: {session.tenant_id}
              </span>
            )}
            <span
              className={
                pipelineState === "ready"
                  ? "inline-flex items-center gap-1.5 rounded-full border border-emerald-400/35 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-200"
                  : pipelineState === "degraded"
                  ? "inline-flex items-center gap-1.5 rounded-full border border-amber-400/35 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-200"
                  : "inline-flex items-center gap-1.5 rounded-full border border-rose-400/35 bg-rose-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-rose-200"
              }
            >
              <span
                aria-hidden
                className={
                  pipelineState === "ready"
                    ? "h-2 w-2 rounded-full bg-emerald-300"
                    : pipelineState === "degraded"
                    ? "h-2 w-2 rounded-full bg-amber-300"
                    : "h-2 w-2 rounded-full bg-rose-300"
                }
              />
              {pipelineState === "ready"
                ? `Pipeline prêt (${status?.apiReady.latencyMs ?? 0} ms)`
                : pipelineState === "degraded"
                ? describeDegraded(status?.components ?? UNKNOWN_COMPONENTS)
                : "Services arrêtés / hors ligne"}
            </span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-white sm:text-2xl">
            Supervision &amp; Lignage STOKORA
          </h1>
          <p className="text-xs text-slate-300/85">
            {status?.checkedAt
              ? `Dernière sonde : ${formatIsoDateTimeFr(status.checkedAt)}. `
              : "En attente de la sonde runtime. "}
            Aucune télémétrie en direct n&apos;est simulée lorsque les conteneurs sont arrêtés.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            ref={drawerTriggerRef}
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="inline-flex min-h-[42px] items-center gap-2 rounded-xl border border-cyan-300/35 bg-cyan-400/15 px-4 text-xs font-semibold text-cyan-100 transition-colors hover:bg-cyan-400/25"
          >
            <GitBranch className="h-4 w-4" aria-hidden />
            Lignage CDC → Delta
          </button>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className="inline-flex min-h-[42px] items-center gap-2 rounded-xl border border-white/15 bg-white/8 px-4 text-xs font-semibold text-white transition-colors hover:border-teal-300/40 hover:bg-white/12 disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden />
            Resonder
          </button>
        </div>
      </header>

      {/* Provenance badges row */}
      <div className="mt-4 flex flex-wrap gap-2.5" aria-label="Badges de provenance des données">
        {badges.map((badge) => (
          <div
            key={badge.id}
            className={
              badge.tone === "cyan"
                ? "stk-glass-pill inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs text-cyan-100"
                : badge.tone === "teal"
                ? "inline-flex items-center gap-2 rounded-xl border border-teal-300/25 bg-teal-500/12 px-3.5 py-2 text-xs text-teal-100 backdrop-blur-md"
                : "inline-flex items-center gap-2 rounded-xl border border-slate-400/25 bg-slate-500/12 px-3.5 py-2 text-xs text-slate-200 backdrop-blur-md"
            }
          >
            <ShieldCheck className="h-3.5 w-3.5 shrink-0 opacity-90" aria-hidden />
            <span className="font-bold tracking-wide">{badge.label}</span>
            <span aria-hidden className="opacity-40">·</span>
            <span className="text-[11.5px] opacity-85">{badge.detail}</span>
          </div>
        ))}
      </div>

      {dataError && (
        <div role="status" className="mt-4 rounded-xl border border-amber-400/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-100">
          {dataError}
        </div>
      )}

      {/* KPI Strip */}
      <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="stk-glass-card p-5">
          <p className="flex items-center justify-between text-[11px] font-bold uppercase tracking-[0.12em] text-cyan-200/80">
            Unités vendues (scope)
            <TrendingUp className="h-4 w-4 text-cyan-300" aria-hidden />
          </p>
          <p className="num mt-3 text-2xl font-bold text-white">
            {overview ? formatCompact(overview.total_units_sold) : "—"}
          </p>
          <p className="mt-1 text-[11.5px] text-slate-300/80">
            {overview ? `Snapshot ${overview.snapshot_id.slice(0, 10)}` : "Hors ligne (aucune donnée fictive)"}
          </p>
        </div>

        <div className="stk-glass-card p-5">
          <p className="flex items-center justify-between text-[11px] font-bold uppercase tracking-[0.12em] text-teal-200/80">
            Taux de disponibilité
            <Layers className="h-4 w-4 text-teal-300" aria-hidden />
          </p>
          <p className="num mt-3 text-2xl font-bold text-white">
            {overview ? formatRatePct(overview.aggregate_availability_rate) : "—"}
          </p>
          <p className="mt-1 text-[11.5px] text-slate-300/80">
            {overview ? `Complétude ${formatRatePct(overview.completeness_rate)}` : "En attente API /health/ready"}
          </p>
        </div>

        <div className="stk-glass-card p-5">
          <p className="flex items-center justify-between text-[11px] font-bold uppercase tracking-[0.12em] text-amber-200/85">
            Taux de rupture
            <AlertTriangle className="h-4 w-4 text-amber-300" aria-hidden />
          </p>
          <p className="num mt-3 text-2xl font-bold text-white">
            {overview ? formatRatePct(overview.aggregate_stockout_rate) : "—"}
          </p>
          <p className="mt-1 text-[11.5px] text-slate-300/80">
            {overview ? `${combinedRows.length} SKU exceptions chargés` : "Périmètre filtré par tenant_id"}
          </p>
        </div>

        <div className="stk-glass-card p-5">
          <p className="flex items-center justify-between text-[11px] font-bold uppercase tracking-[0.12em] text-cyan-200/80">
            Projection D01
            <Database className="h-4 w-4 text-cyan-300" aria-hidden />
          </p>
          <p className="num mt-3 text-2xl font-bold text-white">
            {status?.projection.liveRowCount !== null && status?.projection.liveRowCount !== undefined
              ? status.projection.liveRowCount
              : describeProjection(status?.components.database ?? "unknown")}
          </p>
          <p className="mt-1 text-[11.5px] leading-snug text-slate-300/80">
            {status?.projection.note ?? "reporting.decisions_summary_d01"}
          </p>
        </div>
      </div>

      {/* Near-opaque tabular-nums SKU forecast & exception table */}
      <div className="stk-glass-table-shell mt-6 overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-white/10 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-bold text-white">Exceptions &amp; risques SKU (tenant scopé)</h2>
            <p className="text-[11.5px] text-slate-300/85">
              Surface quasi-opaque à contraste élevé et chiffres alignés, sans flou derrière les données.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="glass-sku-search" className="sr-only">Filtrer les SKU</label>
            <input
              id="glass-sku-search"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filtrer SKU / site…"
              className="field h-9 min-h-[36px] w-44 rounded-xl px-3 text-xs"
            />
            <select
              aria-label="Filtrer par sévérité"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value as "all" | "stockout" | "overstock")}
              className="field field-select h-9 min-h-[36px] w-auto rounded-xl px-3 pr-8 text-xs"
            >
              <option value="all">Tous les statuts</option>
              <option value="stockout">Ruptures (&gt; 0 j)</option>
              <option value="overstock">Surstocks (&gt; 0 j)</option>
            </select>
          </div>
        </div>

        <div className="scroll-area overflow-x-auto">
          <table className="data-table" data-stack>
            <thead>
              <tr>
                <th>SKU</th>
                <th>Site</th>
                <th>Catégorie</th>
                <th className="text-right">Jours rupture</th>
                <th className="text-right">Jours surstock</th>
                <th className="text-right">Taux rupture</th>
                <th className="text-right">Taux surstock</th>
              </tr>
            </thead>
            <tbody>
              {filteredRows.length > 0 ? (
                filteredRows.map((row) => (
                  <tr key={`${row.site_id}-${row.product_id}`}>
                    <td className="font-mono font-semibold text-cyan-200">{row.product_id}</td>
                    <td data-label="Site">{row.site_id}</td>
                    <td data-label="Catégorie">{row.category_id}</td>
                    <td data-label="Jours rupture" className="num text-right font-semibold text-amber-300">{row.stockout_days}</td>
                    <td data-label="Jours surstock" className="num text-right text-teal-300">{row.overstock_days}</td>
                    <td data-label="Taux rupture" className="num text-right">{formatRatePct(row.stockout_rate)}</td>
                    <td data-label="Taux surstock" className="num text-right">{formatRatePct(row.overstock_rate)}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} data-wide className="px-5 py-10 text-center text-xs text-slate-300">
                    {pipelineState === "ready"
                      ? "Aucune exception SKU correspondant aux filtres pour ce tenant."
                      : "Backend STOKORA hors ligne : démarrez l'environnement applicatif pour charger les lignes scopées par tenant."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <LineageDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        stages={lineageStages}
        triggerRef={drawerTriggerRef}
      />
    </section>
  );
}
