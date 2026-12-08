"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CalendarRange, AlertTriangle } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiClient, ApiClientError } from "@/lib/api-client";
import {
  formatCurrency,
  formatEventTypeFr,
  formatInt,
  formatRatePct,
  formatSignedUpliftRatio,
} from "@/lib/format";
import type {
  DashboardOverviewResponse,
  FilterMetadataResponse,
  ForecastMetadataResponse,
} from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { KpiCard } from "@/components/KpiCard";
import { MotionSection } from "@/components/MotionSection";
import {
  EmptyState,
  ErrorBanner,
  ProvenanceBar,
  SkeletonGrid,
  SkeletonPanel,
} from "@/components/StatusStates";

export default function DashboardOverviewPage() {
  const { session, selectedDataset } = useSession();
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [filters, setFilters] = useState<FilterMetadataResponse | null>(null);
  const [data, setData] = useState<DashboardOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [fcMeta, setFcMeta] = useState<ForecastMetadataResponse | null>(null);
  const [pendingDecisionsCount, setPendingDecisionsCount] = useState<number | null>(null);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    apiClient.getForecastMetadata(selectedDataset || undefined, ctrl.signal).then(setFcMeta).catch(() => {});
    apiClient.listDecisions({ status: "pending_human_approval", limit: 1 }, ctrl.signal).then((r) => setPendingDecisionsCount(r.total_count)).catch(() => {});
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  useEffect(() => {
    if (!session || !data) return;
    const ctrl = new AbortController();
    apiClient
      .getFilters(selectedDataset || undefined, ctrl.signal)
      .then((res) => setFilters(res))
      .catch(() => {});
    return () => ctrl.abort();
  }, [session, selectedDataset, data?.snapshot_id]);

  const loadOverview = useCallback(() => {
    if (!session) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getDashboardOverview(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          category_id: categoryId || undefined,
        },
        ctrl.signal
      )
      .then((res) => {
        setData(res);
        setLoading(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, categoryId]);

  useEffect(() => {
    return loadOverview();
  }, [loadOverview, reloadTick]);

  const stockoutChart = (data?.top_stockout_products ?? []).slice(0, 6).map((r) => ({
    label: `${r.product_id} (${r.site_id})`,
    taux: Number((r.stockout_rate * 100).toFixed(2)),
    jours: r.stockout_days,
  }));

  const eventChart = (data?.event_associations ?? [])
    .filter((e) => e.event_type !== "regular" && e.comparable_uplift_pct !== null)
    .slice(0, 8)
    .map((e) => ({
      label: `${e.event_name || formatEventTypeFr(e.event_type)} · ${e.site_id}`,
      uplift: Number(((e.comparable_uplift_pct ?? 0) * 100).toFixed(2)),
    }));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            Pilotage analytique
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Vue d&apos;ensemble
          </h1>
          <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
            Synthèse intégrée : stocks (A01), événements (A02), prévisions (P01/P02) et validations (D01).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Site</span>
            <select
              aria-label="Filtrer par site"
              value={siteId}
              onChange={(e) => setSiteId(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              <option value="">Tous les sites autorisés</option>
              {(filters?.sites ?? []).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Catégorie</span>
            <select
              aria-label="Filtrer par catégorie"
              value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              <option value="">Toutes les catégories</option>
              {(filters?.categories ?? []).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <ProvenanceBar provenance={data} />

      {error ? (
        <ErrorBanner
          status={error.status}
          message={error.message}
          onRetry={() => setReloadTick((t) => t + 1)}
        />
      ) : null}

      {loading && !data ? (
        <>
          <SkeletonGrid count={4} />
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <SkeletonPanel />
            <SkeletonPanel />
          </div>
        </>
      ) : data ? (
        <MotionSection triggerKey={`${data.snapshot_id}-${siteId}-${categoryId}`} className="space-y-6">
          {/* Primary KPI Row */}
          <section aria-label="Indicateurs principaux">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard
                label="Taux de rupture agrégé"
                value={formatRatePct(data.aggregate_stockout_rate)}
                sublabel="Ratio agrégé sur les jours-SKU observés"
                tone="danger"
                prominence="primary"
              />
              <KpiCard
                label="Taux de surstock agrégé"
                value={formatRatePct(data.aggregate_overstock_rate)}
                sublabel="Part des jours au-dessus du seuil de surstock"
                tone="warning"
                prominence="primary"
              />
              <KpiCard
                label="Disponibilité"
                value={formatRatePct(data.aggregate_availability_rate)}
                sublabel="Complément du taux de rupture"
                tone="success"
                prominence="primary"
              />
              <KpiCard
                label="Stock immobilisé (surstock)"
                value={formatCurrency(data.total_immobilized_value_overstock, data.currency)}
                sublabel="Valorisé strictement au coût d'acquisition"
                tone="brand"
                prominence="primary"
              />
            </div>
          </section>

          {/* Secondary KPI Row */}
          <section aria-label="Indicateurs de volume et complétude">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <KpiCard
                label="Quantités vendues"
                value={`${formatInt(data.total_units_sold)} unités`}
                sublabel={`${formatInt(data.observed_sku_days)} jours-SKU observés`}
                prominence="secondary"
              />
              <KpiCard
                label="Valeur moyenne du stock (coût)"
                value={formatCurrency(data.total_avg_inventory_value_at_cost, data.currency)}
                sublabel="Hors prix de vente"
                prominence="secondary"
              />
              <KpiCard
                label="Complétude des observations"
                value={formatRatePct(data.completeness_rate)}
                sublabel={`${formatInt(data.observed_sku_days)} / ${formatInt(data.total_sku_days)} jours-SKU`}
                prominence="secondary"
              />
            </div>
          </section>

          {/* Two Analytical Previews */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* A01 Preview */}
            <section data-animate="item" className="stokora-card p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-[var(--stokora-navy)]">
                    <AlertTriangle className="h-4 w-4 text-[var(--stokora-danger)]" aria-hidden="true" />
                    Produits les plus exposés aux ruptures (A01)
                  </h2>
                  <p className="mt-0.5 text-xs text-[var(--stokora-text-muted)]">
                    Classement par taux de rupture observé (top 6)
                  </p>
                </div>
                <Link
                  href="/ruptures-surstocks"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--stokora-blue)] hover:underline"
                >
                  Détails A01 <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>

              {stockoutChart.length === 0 ? (
                <div className="mt-4">
                  <EmptyState title="Aucune rupture classée" description="Aucun produit ne correspond aux filtres sélectionnés." />
                </div>
              ) : (
                <div className="mt-4 h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={stockoutChart} layout="vertical" margin={{ top: 4, right: 20, left: 10, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E7F2" horizontal={false} />
                      <XAxis type="number" unit="%" tick={{ fontSize: 11, fill: "#525E7A" }} />
                      <YAxis type="category" dataKey="label" width={130} tick={{ fontSize: 11, fill: "#121A36" }} />
                      <Tooltip formatter={(v) => [`${v} %`, "Taux de rupture"]} />
                      <Bar dataKey="taux" fill="#D93848" radius={[0, 6, 6, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </section>

            {/* A02 Preview */}
            <section data-animate="item" className="stokora-card p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-[var(--stokora-navy)]">
                    <CalendarRange className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
                    Associations événementielles observées (A02)
                  </h2>
                  <p className="mt-0.5 text-xs text-[var(--stokora-text-muted)]">
                    Écart vs jours réguliers · <strong>{data.association_label}</strong> · calendrier{" "}
                    {data.calendar_source_type === "simulated" ? "simulé" : data.calendar_source_type}
                  </p>
                </div>
                <Link
                  href="/saisonnalite-evenements"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--stokora-blue)] hover:underline"
                >
                  Détails A02 <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>

              {eventChart.length === 0 ? (
                <div className="mt-4">
                  <EmptyState title="Aucun événement observé" description="Aucune association événementielle disponible pour ce périmètre." />
                </div>
              ) : (
                <div className="mt-4 h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={eventChart} margin={{ top: 8, right: 16, left: 0, bottom: 28 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E7F2" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 10, fill: "#525E7A" }}
                        interval={0}
                        angle={-20}
                        textAnchor="end"
                      />
                      <YAxis unit="%" tick={{ fontSize: 11, fill: "#525E7A" }} />
                      <Tooltip formatter={(v) => [`${Number(v) > 0 ? "+" : ""}${v} %`, "Écart observé"]} />
                      <Bar dataKey="uplift" fill="#6B39D3" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </section>
          </div>

          {/* Attention Table: Top Overstock */}
          <section data-animate="item" className="stokora-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--stokora-border)] px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-[var(--stokora-navy)]">
                  Principaux surstocks immobilisés
                </h2>
                <p className="text-xs text-[var(--stokora-text-muted)]">
                  Classement par taux de surstock et valeur immobilisée au coût d&apos;acquisition
                </p>
              </div>
              <div className="flex gap-3 text-xs font-semibold">
                <Link href="/stocks" className="text-[var(--stokora-blue)] hover:underline">
                  Gestion des stocks →
                </Link>
                <Link href="/ventes" className="text-[var(--stokora-violet)] hover:underline">
                  Analyse des ventes →
                </Link>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead className="bg-[var(--stokora-surface)] text-[11px] uppercase tracking-wider text-[var(--stokora-text-muted)]">
                  <tr>
                    <th className="px-5 py-3">Rang</th>
                    <th className="px-4 py-3">Produit</th>
                    <th className="px-4 py-3">Site</th>
                    <th className="px-4 py-3">Catégorie</th>
                    <th className="px-4 py-3 text-right">Taux surstock</th>
                    <th className="px-4 py-3 text-right">Valeur immobilisée (coût)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {data.top_overstock_products.slice(0, 6).map((row) => (
                    <tr key={`${row.site_id}-${row.product_id}`} className="hover:bg-[var(--stokora-surface)]/60">
                      <td className="px-5 py-3 font-semibold text-[var(--stokora-navy)]">#{row.overstock_rank}</td>
                      <td className="px-4 py-3 font-medium text-[var(--stokora-text)]">{row.product_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{row.site_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{row.category_id}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[#B87009]">
                        {formatRatePct(row.overstock_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-medium text-[var(--stokora-text)]">
                        {formatCurrency(row.immobilized_value_overstock, row.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* Compact Event Association Summary */}
          {data.event_associations.length > 0 ? (
            <section data-animate="item" className="stokora-card p-5">
              <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
                Synthèse rapide des événements ({data.association_label})
              </h2>
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {data.event_associations
                  .filter((e) => e.event_type !== "regular")
                  .slice(0, 4)
                  .map((ev) => (
                    <div
                      key={`${ev.site_id}-${ev.category_id}-${ev.event_type}-${ev.event_name}`}
                      className="rounded-xl border border-[var(--stokora-border)] bg-[var(--stokora-surface)] p-3.5"
                    >
                      <p className="text-xs font-semibold text-[var(--stokora-navy)]">
                        {ev.event_name || formatEventTypeFr(ev.event_type)}
                      </p>
                      <p className="text-[11px] text-[var(--stokora-text-muted)]">
                        {ev.site_id} · {ev.category_id}
                      </p>
                      <p className="tabular-nums mt-2 text-lg font-semibold text-[var(--stokora-violet)]">
                        {formatSignedUpliftRatio(ev.comparable_uplift_pct)}
                      </p>
                      <p className="mt-0.5 text-[10px] text-[var(--stokora-text-muted)]">
                        {ev.association_label} · {ev.event_days} j
                      </p>
                    </div>
                  ))}
              </div>
            </section>
          ) : null}

          {/* Integrated Predictive & Decision Summary (P01, P02, D01) */}
          <section data-animate="item" className="stokora-card p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
                Intelligence prédictive &amp; décisions (P01 · P02 · D01)
              </h2>
              <span className="text-[11px] text-[var(--stokora-text-muted)]">
                Origine simulée : {fcMeta?.latest_complete_origins?.[0] || "—"} · Snapshot : {fcMeta?.snapshot_id?.slice(0, 12) || "—"}
              </span>
            </div>
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Link
                href="/previsions"
                className="rounded-xl border border-[var(--stokora-border)] bg-[var(--stokora-surface)] p-4 transition-colors hover:bg-[var(--stokora-surface-subtle)]"
              >
                <p className="text-xs font-semibold text-[var(--stokora-violet)]">P01 · Prévisions 7 jours</p>
                <p className="mt-1 text-lg font-semibold text-[var(--stokora-navy)]">
                  {fcMeta?.mart_counts?.demand_forecasts_7d?.toLocaleString("fr-FR") ?? "—"} horizons
                </p>
                <p className="mt-0.5 text-[11px] text-[var(--stokora-text-muted)]">
                  Modèle mllib_gbt_regressor · Consulter les courbes →
                </p>
              </Link>
              <Link
                href="/previsions-saisonnieres"
                className="rounded-xl border border-[var(--stokora-border)] bg-[var(--stokora-surface)] p-4 transition-colors hover:bg-[var(--stokora-surface-subtle)]"
              >
                <p className="text-xs font-semibold text-[var(--stokora-violet)]">P02 · Prévisions saisonnières</p>
                <p className="mt-1 text-lg font-semibold text-[var(--stokora-navy)]">
                  {fcMeta?.mart_counts?.seasonal_demand_predictions?.toLocaleString("fr-FR") ?? "—"} séries
                </p>
                <p className="mt-0.5 text-[11px] text-[var(--stokora-text-muted)]">
                  Double modèle RF + Logistique (seuil +20 % exp.) →
                </p>
              </Link>
              <Link
                href="/decisions"
                className="rounded-xl border border-[var(--stokora-border)] bg-[var(--stokora-surface)] p-4 transition-colors hover:bg-[var(--stokora-surface-subtle)]"
              >
                <p className="text-xs font-semibold text-[var(--stokora-violet)]">D01 · Validations humaines</p>
                <p className="mt-1 text-lg font-semibold text-[var(--stokora-navy)]">
                  {pendingDecisionsCount !== null ? `${pendingDecisionsCount} en attente` : "—"}
                </p>
                <p className="mt-0.5 text-[11px] text-[var(--stokora-text-muted)]">
                  Optimisation HiGHS &amp; approbation PostgreSQL →
                </p>
              </Link>
            </div>
          </section>
        </MotionSection>
      ) : null}
    </div>
  );
}
