"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, CalendarDays, ClipboardCheck, PackageX, TrendingUp, Warehouse } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { CHART, ChartFrame, Legend, axisProps, gridProps, tooltipContent } from "@/components/ui/charts";
import {
  ActiveFilters,
  ErrorState,
  FilterSelect,
  LoadingBlock,
  Metric,
  Notice,
  PageHeader,
  Panel,
  RatioBar,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import {
  formatBusinessDate,
  formatCurrency,
  formatInt,
  formatMonth,
  formatRatePct,
  formatSignedRatio,
} from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { authorizedSites, categoryLabel, eventNameLabel, eventTypeLabel, seasonLabel, siteLabel } from "@/lib/labels";
import type { StockRiskRow } from "@/lib/types";

export default function DashboardPage() {
  const { session, selectedDataset } = useSession();
  const { businessDate } = useWorkspace();
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const ds = selectedDataset || undefined;
  const params = { dataset: ds, site_id: siteId || undefined, category_id: categoryId || undefined };

  const filters = useApi((s) => apiClient.getFilters(ds, s), [ds], !!session);
  const overview = useApi((s) => apiClient.getDashboardOverview(params, s), [ds, siteId, categoryId], !!session);
  const trend = useApi((s) => apiClient.getInventoryTrend(params, s), [ds, siteId, categoryId], !!session);
  const sales = useApi((s) => apiClient.getSalesSummary(params, s), [ds, siteId, categoryId], !!session);
  const pending = useApi(
    (s) => apiClient.listDecisions({ status: "pending_human_approval", limit: 1 }, s),
    [],
    !!session
  );
  const scope = usePageReveal(!!overview.data);

  const o = overview.data;
  const trendRows = useMemo(
    () =>
      (trend.data?.items ?? []).map((r) => ({
        month: r.period_month,
        stockout: r.stockout_rate === null ? null : r.stockout_rate * 100,
        overstock: r.overstock_rate === null ? null : r.overstock_rate * 100,
      })),
    [trend.data]
  );

  const siteOptions = authorizedSites(session?.sites, filters.data?.sites).map((s) => ({ value: s, label: siteLabel(s) }));
  const catOptions = (filters.data?.categories ?? []).map((c) => ({ value: c, label: categoryLabel(c) }));
  const chips = [
    ...(siteId ? [{ key: "site", label: siteLabel(siteId), onClear: () => setSiteId("") }] : []),
    ...(categoryId ? [{ key: "cat", label: categoryLabel(categoryId), onClear: () => setCategoryId("") }] : []),
  ];

  // Full event population for the active filters (the overview payload only carries a 10-row extract).
  const eventsAll = useApi(
    (s) => apiClient.getEvents({ dataset: ds, site_id: siteId || undefined, category_id: categoryId || undefined, limit: 200, offset: 0 }, s),
    [ds, siteId, categoryId],
    !!session
  );
  const events = (eventsAll.data?.items ?? [])
    .filter((e) => e.event_type !== "regular" && e.comparable_uplift_pct !== null)
    .sort((a, b) => (b.comparable_uplift_pct ?? 0) - (a.comparable_uplift_pct ?? 0));

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Pilotage"
        title="Vue d'ensemble"
        description="Disponibilité, immobilisation, ventes et décisions en attente, sur le périmètre de votre espace."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <FilterSelect label="Site" value={siteId} onChange={setSiteId} options={siteOptions} allLabel="Tous les sites" />
            <FilterSelect label="Catégorie" value={categoryId} onChange={setCategoryId} options={catOptions} allLabel="Toutes les catégories" />
          </div>
        }
      />
      <ActiveFilters
        items={chips}
        onClearAll={() => {
          setSiteId("");
          setCategoryId("");
        }}
      />

      <DataContext
        provenance={o}
        scope={scopeLabel(session?.tenant_id, siteId, categoryId ? categoryLabel(categoryId) : undefined)}
        businessDate={businessDate ? formatBusinessDate(businessDate) : undefined}
      />

      {overview.error ? (
        <ErrorState status={overview.error.status} message={overview.error.message} onRetry={overview.reload} />
      ) : !o ? (
        <LoadingBlock className="h-[420px]" label="Chargement de la vue d'ensemble" />
      ) : (
        <div aria-busy={overview.loading} className={cx("space-y-6 transition-opacity", overview.loading && "opacity-60")}>
          {/* Row 1 — availability hero + immobilised value */}
          <div className="grid gap-5 xl:grid-cols-12">
            <Panel className="xl:col-span-7" bodyClassName="p-6 sm:p-7">
              <div className="grid gap-7 sm:grid-cols-[1.25fr_1fr]">
                <div>
                  <Metric
                    size="xl"
                    label="Disponibilité agrégée"
                    value={formatRatePct(o.aggregate_availability_rate, 1)}
                    caption={`Jours-SKU sans rupture sur ${formatInt(o.observed_sku_days)} jours-SKU observés.`}
                    tone="healthy"
                  />
                  <div className="mt-5">
                    <RatioBar value={o.aggregate_availability_rate ?? 0} max={1} tone="healthy" label="Disponibilité agrégée" height={8} />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-x-5 gap-y-6 border-line sm:grid-cols-1 sm:border-l sm:pl-7">
                  <Metric size="md" label="Taux de rupture" value={formatRatePct(o.aggregate_stockout_rate)} tone="critical" caption="Jours en rupture / jours observés" />
                  <Metric size="md" label="Taux de surstock" value={formatRatePct(o.aggregate_overstock_rate)} tone="warning" caption="Jours en surstock / jours observés" />
                  <Metric
                    size="sm"
                    label="Complétude des données"
                    value={formatRatePct(o.completeness_rate, 1)}
                    caption={`${formatInt(o.total_sku_days - o.observed_sku_days)} jours-SKU manquants`}
                    className="col-span-2 sm:col-span-1"
                  />
                </div>
              </div>
            </Panel>

            <Panel tone="dark" className="xl:col-span-5" bodyClassName="flex h-full flex-col justify-between gap-6 p-6 sm:p-7">
              <div>
                <p className="flex items-center gap-2 text-[12.5px] font-semibold text-white/60">
                  <Warehouse className="h-4 w-4 text-sky" aria-hidden /> Valeur immobilisée en surstock
                </p>
                <p className="num mt-3 text-[40px] font-extrabold leading-none tracking-[-0.03em] text-white sm:text-[46px]">
                  {formatCurrency(o.total_immobilized_value_overstock, o.currency)}
                </p>
                <p className="mt-2 text-[12.5px] text-white/55">Valeur au coût des unités au-delà du seuil de surstock.</p>
              </div>
              <div className="grid grid-cols-2 gap-4 border-t border-white/10 pt-5">
                <div>
                  <p className="text-[12px] font-semibold text-white/55">Stock moyen au coût</p>
                  <p className="num mt-1.5 text-lg font-bold text-white">{formatCurrency(o.total_avg_inventory_value_at_cost, o.currency)}</p>
                </div>
                <div>
                  <p className="text-[12px] font-semibold text-white/55">Unités vendues</p>
                  <p className="num mt-1.5 text-lg font-bold text-white">{formatInt(o.total_units_sold)}</p>
                </div>
              </div>
            </Panel>
          </div>

          {/* Row 2 — monthly trend + work queue */}
          <div className="grid gap-5 xl:grid-cols-12">
            <Panel
              className="xl:col-span-8"
              title="Évolution mensuelle des ruptures et surstocks"
              subtitle="Taux calculés sur la population complète filtrée (somme des jours / somme des jours observés)."
            >
              {trend.error ? (
                <ErrorState status={trend.error.status} message={trend.error.message} onRetry={trend.reload} />
              ) : !trend.data ? (
                <LoadingBlock className="h-[280px]" />
              ) : (
                <ChartFrame
                  caption="Taux mensuels de rupture et de surstock"
                  legend={
                    <Legend
                      items={[
                        { label: "Taux de rupture", color: CHART.stockout },
                        { label: "Taux de surstock", color: CHART.overstock },
                      ]}
                    />
                  }
                  table={{
                    columns: ["Mois", "Rupture", "Surstock"],
                    rows: (trend.data.items ?? []).map((r) => [formatMonth(r.period_month), formatRatePct(r.stockout_rate), formatRatePct(r.overstock_rate)]),
                  }}
                >
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={trendRows} margin={{ top: 6, right: 8, left: -14, bottom: 0 }}>
                      <CartesianGrid {...gridProps} />
                      <XAxis dataKey="month" {...axisProps} tickFormatter={(m: string) => formatMonth(m, "short")} minTickGap={24} />
                      <YAxis {...axisProps} tickFormatter={(v: number) => `${v.toLocaleString("fr-FR")} %`} width={56} />
                      <Tooltip
                        cursor={{ stroke: CHART.muted, strokeDasharray: "3 3" }}
                        content={tooltipContent(
                          (p) =>
                            p.map((e) => ({
                              label: e.dataKey === "stockout" ? "Rupture" : "Surstock",
                              value: e.value == null ? "Indisponible" : `${Number(e.value).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} %`,
                              color: e.color,
                            })),
                          (l) => formatMonth(String(l))
                        )}
                      />
                      <Line type="linear" dataKey="stockout" stroke={CHART.stockout} strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
                      <Line type="linear" dataKey="overstock" stroke={CHART.overstock} strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </ChartFrame>
              )}
            </Panel>

            <div className="flex flex-col gap-5 xl:col-span-4">
              <Link
                href="/decisions"
                data-reveal
                className="group panel flex items-start justify-between gap-4 p-5 transition-colors hover:border-[#c9c3f5]"
              >
                <div>
                  <p className="flex items-center gap-2 text-[12.5px] font-semibold text-ink-3">
                    <ClipboardCheck className="h-4 w-4 text-indigo" aria-hidden /> Décisions en attente de validation
                  </p>
                  <p className="num mt-3 text-[36px] font-extrabold leading-none tracking-[-0.03em] text-midnight">
                    {pending.data ? formatInt(pending.data.total_count) : pending.error ? "—" : "…"}
                  </p>
                  <p className="mt-2 text-[12.5px] text-ink-3">Recommandations de réapprovisionnement à approuver ou rejeter.</p>
                </div>
                <ArrowUpRight className="h-5 w-5 shrink-0 text-ink-4 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-indigo" aria-hidden />
              </Link>
              <Link
                href="/previsions"
                data-reveal
                className="group panel flex items-start justify-between gap-4 p-5 transition-colors hover:border-[#c9c3f5]"
              >
                <div>
                  <p className="flex items-center gap-2 text-[12.5px] font-semibold text-ink-3">
                    <CalendarDays className="h-4 w-4 text-blue" aria-hidden /> Dernière origine de prévision
                  </p>
                  <p className="mt-3 text-xl font-bold text-midnight">{businessDate ? formatBusinessDate(businessDate) : "—"}</p>
                  <p className="mt-2 text-[12.5px] text-ink-3">Prévisions 7 jours des ventes observables, par produit et site.</p>
                </div>
                <ArrowUpRight className="h-5 w-5 shrink-0 text-ink-4 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-indigo" aria-hidden />
              </Link>
            </div>
          </div>

          {/* Row 3 — risk leaders per site */}
          <div className="grid gap-5 lg:grid-cols-2">
            <RiskLeaders
              title="Produits les plus exposés aux ruptures"
              icon={<PackageX className="h-4 w-4 text-critical" aria-hidden />}
              rows={o.top_stockout_products}
              kind="stockout"
            />
            <RiskLeaders
              title="Produits les plus exposés aux surstocks"
              icon={<Warehouse className="h-4 w-4 text-warning" aria-hidden />}
              rows={o.top_overstock_products}
              kind="overstock"
            />
          </div>

          {/* Row 4 — sales by season + event associations */}
          <div className="grid gap-5 xl:grid-cols-12">
            <Panel
              className="xl:col-span-7"
              title="Chiffre d'affaires par saison"
              subtitle="Somme sur toutes les années observées, population complète filtrée."
              actions={
                <Link href="/ventes" className="text-xs font-semibold text-indigo hover:underline">
                  Analyse des ventes
                </Link>
              }
            >
              {sales.error ? (
                <ErrorState status={sales.error.status} message={sales.error.message} onRetry={sales.reload} />
              ) : !sales.data ? (
                <LoadingBlock className="h-[240px]" />
              ) : (
                <SeasonRevenue data={sales.data} />
              )}
            </Panel>

            <Panel
              className="xl:col-span-5"
              title="Événements et ventes"
              subtitle={
                <span className="flex flex-wrap items-center gap-1.5">
                  <StatusPill tone="info">Association observée</StatusPill>
                  {o.calendar_source_type === "simulated" && <StatusPill tone="neutral">Calendrier simulé</StatusPill>}
                  <span className="text-ink-3">6 écarts les plus élevés</span>
                </span>
              }
              actions={
                <Link href="/saisonnalite-evenements" className="text-xs font-semibold text-indigo hover:underline">
                  Détail
                </Link>
              }
            >
              {events.length === 0 ? (
                <p className="text-sm text-ink-3">Aucune association événementielle comparable pour ce périmètre.</p>
              ) : (
                <ul className="divide-y divide-line">
                  {events.slice(0, 6).map((e, i) => (
                    <li key={`${e.site_id}-${e.category_id}-${e.event_name}-${i}`} className="flex items-center justify-between gap-3 py-2.5">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-ink">{eventNameLabel(e.event_name)}</p>
                        <p className="truncate text-xs text-ink-3">
                          {eventTypeLabel(e.event_type)} · {categoryLabel(e.category_id)} · {siteLabel(e.site_id)}
                        </p>
                      </div>
                      <span className="num shrink-0 text-sm font-bold text-indigo-strong">{formatSignedRatio(e.comparable_uplift_pct)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-3 text-xs leading-relaxed text-ink-3">
                Écart des ventes moyennes journalières par rapport aux jours réguliers comparables. Une association n&apos;établit pas
                de causalité.
              </p>
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}

function RiskLeaders({
  title,
  icon,
  rows,
  kind,
}: {
  title: string;
  icon: React.ReactNode;
  rows: StockRiskRow[];
  kind: "stockout" | "overstock";
}) {
  // Ranks are computed per site by the gold mart: group by site so "#1" is never shown twice in one list.
  const bySite = new Map<string, StockRiskRow[]>();
  for (const r of rows) {
    const list = bySite.get(r.site_id) ?? [];
    list.push(r);
    bySite.set(r.site_id, list);
  }
  const rank = (r: StockRiskRow) => (kind === "stockout" ? r.stockout_rank : r.overstock_rank);
  const rate = (r: StockRiskRow) => (kind === "stockout" ? r.stockout_rate : r.overstock_rate);
  const max = Math.max(0.0001, ...rows.map(rate));
  return (
    <Panel
      title={
        <span className="flex items-center gap-2">
          {icon}
          {title}
        </span>
      }
      subtitle="Classement par site (rang calculé séparément pour chaque site)."
      actions={
        <Link href={`/ruptures-surstocks${kind === "overstock" ? "?vue=surstocks" : ""}`} className="text-xs font-semibold text-indigo hover:underline">
          Tout voir
        </Link>
      }
    >
      {rows.length === 0 ? (
        <p className="text-sm text-ink-3">Aucun produit concerné sur ce périmètre.</p>
      ) : (
        <div className="space-y-4">
          {Array.from(bySite.entries())
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([site, list]) => (
              <div key={site}>
                <p className="mb-1.5 text-[11px] font-bold uppercase tracking-[0.08em] text-ink-3">{siteLabel(site)}</p>
                <ul className="space-y-2">
                  {list
                    .slice()
                    .sort((a, b) => rank(a) - rank(b))
                    .map((r) => (
                      <li key={`${r.site_id}-${r.product_id}`} className="grid grid-cols-[2.25rem_minmax(0,1fr)_5.5rem] items-center gap-3">
                        <span className="num text-xs font-bold text-ink-3" title="Rang au sein du site">
                          #{rank(r)}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-ink">
                            {r.product_id} <span className="font-normal text-ink-3">· {categoryLabel(r.category_id)}</span>
                          </p>
                          <div className="mt-1">
                            <RatioBar value={rate(r)} max={max} tone={kind === "stockout" ? "critical" : "warning"} label={`${r.product_id} ${siteLabel(r.site_id)}`} height={5} />
                          </div>
                        </div>
                        <span className="num text-right text-sm font-bold text-ink">{formatRatePct(rate(r))}</span>
                      </li>
                    ))}
                </ul>
              </div>
            ))}
        </div>
      )}
    </Panel>
  );
}

function SeasonRevenue({ data }: { data: import("@/lib/types").SalesSummaryResponse }) {
  const order = ["winter", "spring", "summer", "autumn"];
  const agg = new Map<string, { revenue: number; units: number }>();
  for (const r of data.by_period) {
    const k = r.season_label ?? "";
    const cur = agg.get(k) ?? { revenue: 0, units: 0 };
    cur.revenue += Number(r.revenue_total);
    cur.units += r.units_sold_total;
    agg.set(k, cur);
  }
  const rows = order.filter((s) => agg.has(s)).map((s) => ({ season: s, revenue: agg.get(s)!.revenue, units: agg.get(s)!.units }));
  const best = rows.reduce((m, r) => (r.revenue > m ? r.revenue : m), 0);
  return (
    <div className="grid gap-6 md:grid-cols-[1fr_1.5fr]">
      <div className="space-y-5">
        <Metric size="lg" label="Chiffre d'affaires total" value={formatCurrency(data.totals.revenue_total, data.currency)} icon={<TrendingUp className="h-4 w-4 text-indigo" aria-hidden />} />
        <Metric size="sm" label="Unités vendues" value={formatInt(data.totals.units_sold_total)} />
        <p className="text-xs text-ink-3">{formatInt(data.source_row_count)} lignes agrégées côté serveur.</p>
      </div>
      <ChartFrame
        caption="Chiffre d'affaires par saison"
        height={220}
        table={{ columns: ["Saison", "Chiffre d'affaires", "Unités"], rows: rows.map((r) => [seasonLabel(r.season), formatCurrency(r.revenue, data.currency), formatInt(r.units)]) }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 6, right: 4, left: -6, bottom: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="season" {...axisProps} tickFormatter={(s: string) => seasonLabel(s)} />
            <YAxis {...axisProps} width={64} tickFormatter={(v: number) => new Intl.NumberFormat("fr-FR", { notation: "compact" }).format(v)} />
            <Tooltip
              cursor={{ fill: "rgba(75,59,208,0.06)" }}
              content={tooltipContent(
                (p) => [{ label: "Chiffre d'affaires", value: formatCurrency(Number(p[0]?.value ?? 0), data.currency) }],
                (l) => seasonLabel(String(l))
              )}
            />
            <Bar dataKey="revenue" radius={[6, 6, 0, 0]} isAnimationActive={false} maxBarSize={56}>
              {rows.map((r) => (
                <Cell key={r.season} fill={r.revenue === best ? CHART.indigo : "#b9b2f0"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </ChartFrame>
      {rows.length === 0 && <Notice tone="info">Aucune vente sur ce périmètre.</Notice>}
    </div>
  );
}
