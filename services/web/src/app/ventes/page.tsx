"use client";

import React, { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSession } from "@/components/SessionContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { CHART, ChartFrame, axisProps, gridProps, tooltipContent } from "@/components/ui/charts";
import {
  ActiveFilters,
  EmptyState,
  ErrorState,
  FilterSelect,
  LoadingBlock,
  Metric,
  PageHeader,
  Pagination,
  Panel,
  RatioBar,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatCurrency, formatDecimal, formatInt, formatSignedRatio } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { SEASON_ORDER, allSitesLabel, authorizedSites, categoryLabel, seasonLabel, siteLabel } from "@/lib/labels";
import type { SalesAggregateRow, SalesSummaryResponse } from "@/lib/types";

const PAGE = 25;
const SEASON_COLORS: Record<string, string> = { winter: CHART.blue, spring: CHART.healthy, summer: CHART.indigo, autumn: CHART.violet };

export default function SalesPage() {
  const { session, selectedDataset } = useSession();
  const ds = selectedDataset || undefined;
  const [offset, setOffset] = useState(0);
  const [siteId, setSiteIdRaw] = useState("");
  const [categoryId, setCategoryIdRaw] = useState("");
  const [season, setSeasonRaw] = useState("");
  const reset = (fn: (v: string) => void) => (v: string) => {
    setOffset(0);
    fn(v);
  };
  const setSiteId = reset(setSiteIdRaw);
  const setCategoryId = reset(setCategoryIdRaw);
  const setSeason = reset(setSeasonRaw);

  const p = { dataset: ds, site_id: siteId || undefined, category_id: categoryId || undefined, season_label: season || undefined };
  const filters = useApi((s) => apiClient.getFilters(ds, s), [ds], !!session);
  const summary = useApi((s) => apiClient.getSalesSummary(p, s), [ds, siteId, categoryId, season], !!session);
  const detail = useApi((s) => apiClient.getSeasonality({ ...p, limit: PAGE, offset }, s), [ds, siteId, categoryId, season, offset], !!session);
  const scope = usePageReveal(!!summary.data);

  const chips = [
    ...(siteId ? [{ key: "site", label: siteLabel(siteId), onClear: () => setSiteId("") }] : []),
    ...(categoryId ? [{ key: "cat", label: categoryLabel(categoryId), onClear: () => setCategoryId("") }] : []),
    ...(season ? [{ key: "season", label: seasonLabel(season), onClear: () => setSeason("") }] : []),
  ];
  const d = summary.data;

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Analytique"
        code="A02"
        title="Analyse des ventes"
        description="Chiffre d'affaires et volumes par saison, catégorie, site et produit — agrégés côté serveur sur toute la population filtrée."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <FilterSelect className="w-[184px]" label="Site" value={siteId} onChange={setSiteId} allLabel={allSitesLabel(session?.sites)} options={authorizedSites(session?.sites, filters.data?.sites).map((s) => ({ value: s, label: siteLabel(s) }))} />
            <FilterSelect className="w-[184px]" label="Catégorie" value={categoryId} onChange={setCategoryId} allLabel="Toutes" options={(filters.data?.categories ?? []).map((c) => ({ value: c, label: categoryLabel(c) }))} />
            <FilterSelect className="w-[184px]" label="Saison" value={season} onChange={setSeason} allLabel="Toutes" options={SEASON_ORDER.map((s) => ({ value: s, label: seasonLabel(s) }))} />
          </div>
        }
      />
      <ActiveFilters items={chips} onClearAll={() => { setSiteId(""); setCategoryId(""); setSeason(""); }} />
      <DataContext
        provenance={summary.error ? null : (d ?? undefined)}
        scope={scopeLabel(session, siteId, [categoryId && categoryLabel(categoryId), season && seasonLabel(season)].filter(Boolean).join(" · ") || undefined)}
        extra={d ? [{ k: "Lignes agrégées", v: formatInt(d.source_row_count) }, { k: "Calendrier", v: d.calendar_source_type === "simulated" ? "simulé" : d.calendar_source_type }] : undefined}
      />

      {summary.error ? (
        <ErrorState status={summary.error.status} message={summary.error.message} onRetry={summary.reload} />
      ) : !d ? (
        <div className="space-y-6">
          <LoadingBlock className="h-[210px]" />
          <LoadingBlock className="h-[445px]" />
        </div>
      ) : d.source_row_count === 0 ? (
        <EmptyState title="Aucune vente pour ce périmètre" description="Retirez un filtre pour élargir l'analyse." />
      ) : (
        <div aria-busy={summary.loading} className={cx("space-y-6", summary.loading && "opacity-60")}>
          <div data-reveal className="grid gap-5 lg:grid-cols-12">
            <div className="panel p-6 lg:col-span-6">
              <Metric size="xl" label="Chiffre d'affaires" value={formatCurrency(d.totals.revenue_total, d.currency)} />
              <p className="mt-3 text-[12.5px] text-ink-3">Somme exacte côté serveur sur {formatInt(d.source_row_count)} lignes produit × site × saison.</p>
            </div>
            <div className="panel grid grid-cols-2 content-start gap-5 p-6 lg:col-span-6 sm:grid-cols-3">
              <Metric size="lg" label="Unités vendues" value={formatInt(d.totals.units_sold_total)} />
              <Metric size="lg" label="Moyenne journalière" value={formatDecimal(d.totals.avg_daily_units, 1)} unit="u / jour-SKU" />
              <Metric size="lg" label="Jours-SKU observés" value={formatInt(d.totals.observed_sku_days)} className="col-span-2 sm:col-span-1" />
            </div>
          </div>

          <Panel title="Chiffre d'affaires par saison et par année" subtitle="Ordre chronologique ; chaque barre est une saison d'une année observée.">
            <PeriodChart data={d} />
          </Panel>

          <div className="grid items-start gap-5 xl:grid-cols-3">
            <Breakdown title="Par catégorie" rows={d.by_category} label={(r) => categoryLabel(r.category_id)} currency={d.currency} total={Number(d.totals.revenue_total)} />
            <Breakdown title="Par site" rows={d.by_site} label={(r) => siteLabel(r.site_id)} currency={d.currency} total={Number(d.totals.revenue_total)} />
            <Panel title="Produits les plus contributeurs" subtitle="10 premiers par chiffre d'affaires." bodyClassName="p-0">
              <ol className="divide-y divide-line">
                {d.top_products_by_revenue.map((r, i) => (
                  <li key={r.product_id} className="flex items-center gap-3 px-5 py-2.5 sm:px-6">
                    <span className="num w-6 text-xs font-bold text-ink-3">{i + 1}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold text-ink">{r.product_id}</span>
                      {r.category_id && <span className="block text-[11.5px] text-ink-3">{categoryLabel(r.category_id)}</span>}
                    </span>
                    <span className="num text-right text-sm font-bold text-ink">{formatCurrency(r.revenue_total, d.currency)}</span>
                  </li>
                ))}
              </ol>
            </Panel>
          </div>
        </div>
      )}

      <Panel title="Détail saisonnier" subtitle="Une ligne par produit, site, année et saison." bodyClassName="p-0">
        {detail.error ? (
          <div className="p-5">
            <ErrorState status={detail.error.status} message={detail.error.message} onRetry={detail.reload} />
          </div>
        ) : !detail.data ? (
          <LoadingBlock className="m-5 h-[360px] border-0 shadow-none" />
        ) : (
          <>
            <div aria-busy={detail.loading} className={cx("scroll-area max-h-[560px] overflow-auto", detail.loading && "opacity-60")}>
              <table className="data-table" data-density="compact">
                <caption className="sr-only">Ventes saisonnières par produit et site</caption>
                <thead>
                  <tr>
                    <th scope="col">Période</th>
                    <th scope="col">Produit</th>
                    <th scope="col">Site</th>
                    <th scope="col" className="text-right">Unités</th>
                    <th scope="col" className="text-right">Chiffre d&apos;affaires</th>
                    <th scope="col" className="text-right">Moy. journalière</th>
                    <th scope="col" className="text-right" title="Ventes moyennes de la saison rapportées à la moyenne annuelle du produit">Indice saisonnier</th>
                    <th scope="col" className="text-right">Évolution annuelle</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.data.items.map((r) => (
                    <tr key={`${r.site_id}-${r.product_id}-${r.year}-${r.season_label}`}>
                      <td className="whitespace-nowrap">
                        {seasonLabel(r.season_label)} {r.year}
                      </td>
                      <td>
                        <span className="font-semibold text-ink">{r.product_id}</span>
                        <span className="block text-[11.5px] text-ink-3">{categoryLabel(r.category_id)}</span>
                      </td>
                      <td className="whitespace-nowrap">{siteLabel(r.site_id)}</td>
                      <td className="num text-right">{formatInt(r.units_sold_total)}</td>
                      <td className="num whitespace-nowrap text-right">{formatCurrency(r.revenue_total, r.currency)}</td>
                      <td className="num text-right">{formatDecimal(r.avg_daily_units, 1)}</td>
                      <td className="num text-right">{r.seasonal_demand_index === null ? "—" : `${formatDecimal(r.seasonal_demand_index, 2)}×`}</td>
                      <td className="num text-right">
                        {r.yoy_growth_pct === null ? (
                          <StatusPill tone="neutral">Sans référence</StatusPill>
                        ) : (
                          <span className={r.yoy_growth_pct >= 0 ? "text-healthy-ink" : "text-critical-ink"}>{formatSignedRatio(r.yoy_growth_pct)}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination offset={offset} limit={PAGE} total={detail.data.pagination.total_count} onChange={setOffset} />
          </>
        )}
      </Panel>
    </div>
  );
}

function PeriodChart({ data }: { data: SalesSummaryResponse }) {
  const rows = data.by_period.map((r) => ({
    key: `${seasonLabel(r.season_label)} ${r.year}`,
    season: r.season_label ?? "",
    revenue: Number(r.revenue_total),
    units: r.units_sold_total,
    raw: r.revenue_total,
  }));
  return (
    <ChartFrame
      caption="Chiffre d'affaires par saison et par année"
      height={300}
      legend={
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-3">
          {SEASON_ORDER.map((s) => (
            <li key={s} className="flex items-center gap-1.5">
              <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: SEASON_COLORS[s] }} />
              {seasonLabel(s)}
            </li>
          ))}
        </ul>
      }
      table={{ columns: ["Période", "Chiffre d'affaires", "Unités"], rows: rows.map((r) => [r.key, formatCurrency(r.raw, data.currency), formatInt(r.units)]) }}
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 6, right: 4, left: -4, bottom: 0 }}>
          <CartesianGrid {...gridProps} />
          <XAxis dataKey="key" {...axisProps} interval="preserveStartEnd" minTickGap={14} />
          <YAxis {...axisProps} width={64} tickFormatter={(v: number) => new Intl.NumberFormat("fr-FR", { notation: "compact" }).format(v)} />
          <Tooltip
            cursor={{ fill: "rgba(75,59,208,0.06)" }}
            content={tooltipContent((pl) => {
              const row = pl[0]?.payload as { raw?: string; units?: number } | undefined;
              return [
                { label: "Chiffre d'affaires", value: formatCurrency(row?.raw ?? "0", data.currency) },
                { label: "Unités", value: formatInt(row?.units ?? 0) },
              ];
            })}
          />
          <Bar dataKey="revenue" radius={[5, 5, 0, 0]} isAnimationActive={false} maxBarSize={40}>
            {rows.map((r) => (
              <Cell key={r.key} fill={SEASON_COLORS[r.season] ?? CHART.indigo} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

function Breakdown({
  title,
  rows,
  label,
  currency,
  total,
}: {
  title: string;
  rows: SalesAggregateRow[];
  label: (r: SalesAggregateRow) => string;
  currency: string;
  total: number;
}) {
  const sorted = rows.slice().sort((a, b) => Number(b.revenue_total) - Number(a.revenue_total));
  return (
    <Panel title={title} subtitle="Part du chiffre d'affaires filtré.">
      <ul className="space-y-4">
        {sorted.map((r) => {
          const share = total > 0 ? Number(r.revenue_total) / total : 0;
          return (
            <li key={label(r)}>
              <div className="mb-1.5 flex items-baseline justify-between gap-3">
                <span className="truncate text-sm font-semibold text-ink">{label(r)}</span>
                <span className="num text-sm font-bold text-ink">{formatCurrency(r.revenue_total, currency)}</span>
              </div>
              <RatioBar value={share} max={1} tone="brand" label={`Part ${label(r)}`} height={6} />
              <p className="num mt-1 text-[11.5px] text-ink-3">
                {(share * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} % · {formatInt(r.units_sold_total)} unités
              </p>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
