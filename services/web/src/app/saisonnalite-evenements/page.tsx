"use client";

import React, { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSession } from "@/components/SessionContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { CHART, ChartFrame, Legend, axisProps, gridProps, tooltipContent } from "@/components/ui/charts";
import {
  ActiveFilters,
  EmptyState,
  ErrorState,
  FilterSelect,
  LoadingBlock,
  Notice,
  PageHeader,
  Panel,
  SegmentedControl,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatCurrency, formatDecimal, formatInt, formatSignedRatio } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { SEASON_ORDER, allSitesLabel, authorizedSites, categoryLabel, eventNameLabel, eventTypeLabel, seasonLabel, siteLabel } from "@/lib/labels";
import type { EventSalesRow } from "@/lib/types";

const SITE_COLORS = [CHART.indigo, CHART.sky, CHART.violet, CHART.blue];

export default function EventsPage() {
  const { session, selectedDataset } = useSession();
  const ds = selectedDataset || undefined;
  const [siteId, setSiteId] = useState("");
  const [eventType, setEventType] = useState("");
  const [chartCategory, setChartCategory] = useState("");

  const filters = useApi((s) => apiClient.getFilters(ds, s), [ds], !!session);
  // 64 rows for the demo tenant (sites × categories × events): fetch the full authorised population in one request.
  const events = useApi(
    (s) => apiClient.getEvents({ dataset: ds, site_id: siteId || undefined, event_type: eventType || undefined, limit: 200, offset: 0 }, s),
    [ds, siteId, eventType],
    !!session
  );
  const rankings = useApi((s) => apiClient.getProductRankings({ dataset: ds, limit: 200, offset: 0 }, s), [ds], !!session);
  const scope = usePageReveal(!!events.data);

  const items = events.data?.items ?? [];
  const categories = useMemo(() => Array.from(new Set(items.map((i) => i.category_id))).sort(), [items]);
  const sites = useMemo(() => Array.from(new Set(items.map((i) => i.site_id))).sort(), [items]);
  const activeCat = chartCategory && categories.includes(chartCategory) ? chartCategory : categories[0] ?? "";
  const comparable = items.filter((i) => i.event_type !== "regular");

  const chartRows = useMemo(() => {
    const byEvent = new Map<string, Record<string, number | string | null>>();
    for (const r of comparable) {
      if (r.category_id !== activeCat) continue;
      const row = byEvent.get(r.event_name) ?? { event: r.event_name };
      row[r.site_id] = r.comparable_uplift_pct === null ? null : r.comparable_uplift_pct * 100;
      byEvent.set(r.event_name, row);
    }
    return Array.from(byEvent.values());
  }, [comparable, activeCat]);

  const calendarSimulated = items.some((i) => i.calendar_source_type === "simulated");
  const truncated = events.data && events.data.items.length < events.data.pagination.total_count;
  const chips = [
    ...(siteId ? [{ key: "site", label: siteLabel(siteId), onClear: () => setSiteId("") }] : []),
    ...(eventType ? [{ key: "type", label: eventTypeLabel(eventType), onClear: () => setEventType("") }] : []),
  ];

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Analytique"
        code="A02"
        title="Saisonnalité et événements"
        description="Ventes observées pendant les jours fériés et événements commerciaux, comparées aux jours réguliers de même catégorie et de même site."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <FilterSelect label="Site" value={siteId} onChange={setSiteId} allLabel={allSitesLabel(session?.sites)} options={authorizedSites(session?.sites, filters.data?.sites).map((s) => ({ value: s, label: siteLabel(s) }))} />
            <FilterSelect
              label="Type de jour"
              value={eventType}
              onChange={setEventType}
              allLabel="Tous"
              options={(filters.data?.event_types ?? []).map((t) => ({ value: t, label: eventTypeLabel(t) }))}
            />
          </div>
        }
      />
      <ActiveFilters items={chips} onClearAll={() => { setSiteId(""); setEventType(""); }} />

      <div data-reveal className="flex flex-wrap items-center gap-2">
        <StatusPill tone="info">Association observée</StatusPill>
        {calendarSimulated && <StatusPill tone="neutral">Calendrier simulé</StatusPill>}
        <span className="text-[12.5px] text-ink-3">
          Les écarts décrivent une coïncidence entre un type de jour et le niveau des ventes ; ils ne prouvent pas un effet causal.
        </span>
      </div>

      <DataContext provenance={events.error ? null : (events.data ?? undefined)} scope={scopeLabel(session, siteId, eventType ? eventTypeLabel(eventType) : undefined)} />

      {events.error ? (
        <ErrorState status={events.error.status} message={events.error.message} onRetry={events.reload} />
      ) : !events.data ? (
        <LoadingBlock className="h-[460px]" />
      ) : items.length === 0 ? (
        <EmptyState title="Aucun événement pour ces filtres" description="Retirez un filtre pour élargir l'analyse." />
      ) : (
        <div aria-busy={events.loading} className={cx("space-y-6", events.loading && "opacity-60")}>
          {truncated && <Notice tone="warning">Affichage partiel : {formatInt(items.length)} lignes sur {formatInt(events.data.pagination.total_count)}.</Notice>}

          <Panel
            title="Écart de ventes par événement et par site"
            subtitle="Ventes moyennes journalières pendant l'événement, comparées aux jours réguliers de la même catégorie et du même site."
            actions={
              categories.length > 1 ? (
                <SegmentedControl
                  ariaLabel="Catégorie du graphique"
                  size="sm"
                  value={activeCat}
                  onChange={setChartCategory}
                  options={categories.map((c) => ({ value: c, label: categoryLabel(c) }))}
                />
              ) : null
            }
          >
            {chartRows.length === 0 ? (
              <p className="text-sm text-ink-3">Aucun événement comparable pour cette catégorie.</p>
            ) : (
              <ChartFrame
                caption={`Écart de ventes par événement, catégorie ${categoryLabel(activeCat)}, par site`}
                height={Math.max(260, chartRows.length * 54)}
                legend={<Legend items={sites.map((s, i) => ({ label: siteLabel(s), color: SITE_COLORS[i % SITE_COLORS.length] }))} />}
                table={{
                  columns: ["Événement", ...sites.map(siteLabel)],
                  rows: chartRows.map((r) => [
                    eventNameLabel(String(r.event)),
                    ...sites.map((s) => (r[s] === null || r[s] === undefined ? "Indisponible" : formatSignedRatio(Number(r[s]) / 100))),
                  ]),
                }}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartRows} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 0 }} barGap={3}>
                    <CartesianGrid {...gridProps} horizontal={false} vertical />
                    <XAxis type="number" {...axisProps} tickFormatter={(v: number) => `${v > 0 ? "+" : ""}${v.toLocaleString("fr-FR")} %`} />
                    <YAxis type="category" dataKey="event" {...axisProps} width={150} tickFormatter={(e: string) => eventNameLabel(e)} />
                    <ReferenceLine x={0} stroke={CHART.axis} />
                    <Tooltip
                      cursor={{ fill: "rgba(75,59,208,0.05)" }}
                      content={tooltipContent(
                        (p) =>
                          p.map((e) => ({
                            label: siteLabel(String(e.dataKey)),
                            value: e.value == null ? "Indisponible" : formatSignedRatio(Number(e.value) / 100),
                            color: e.color,
                          })),
                        (l) => eventNameLabel(String(l))
                      )}
                    />
                    {sites.map((s, i) => (
                      <Bar key={s} dataKey={s} fill={SITE_COLORS[i % SITE_COLORS.length]} radius={[0, 4, 4, 0]} isAnimationActive={false} maxBarSize={16} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </ChartFrame>
            )}
          </Panel>

          <Panel title="Toutes les associations" subtitle={`${formatInt(items.length)} combinaisons site × catégorie × type de jour.`} bodyClassName="p-0">
            <div className="scroll-area max-h-[560px] overflow-auto">
              <table className="data-table" data-density="compact">
                <caption className="sr-only">Ventes par événement, catégorie et site</caption>
                <thead>
                  <tr>
                    <th scope="col">Événement</th>
                    <th scope="col">Catégorie</th>
                    <th scope="col">Site</th>
                    <th scope="col" className="text-right">Jours</th>
                    <th scope="col" className="text-right">Moy. journalière</th>
                    <th scope="col" className="text-right">Réf. jours réguliers</th>
                    <th scope="col" className="text-right">Écart observé</th>
                    <th scope="col" className="text-right">Chiffre d&apos;affaires</th>
                  </tr>
                </thead>
                <tbody>
                  {items
                    .slice()
                    .sort(sortEvents)
                    .map((r) => (
                      <tr key={`${r.site_id}-${r.category_id}-${r.event_type}-${r.event_name}`}>
                        <td>
                          <span className="font-semibold text-ink">{eventNameLabel(r.event_name)}</span>
                          <span className="block text-[11.5px] text-ink-3">{eventTypeLabel(r.event_type)}</span>
                        </td>
                        <td>{categoryLabel(r.category_id)}</td>
                        <td className="whitespace-nowrap">{siteLabel(r.site_id)}</td>
                        <td className="num text-right">{formatInt(r.event_days)}</td>
                        <td className="num text-right">{formatDecimal(r.avg_daily_units, 2)}</td>
                        <td className="num text-right">{r.regular_avg_daily_units === null ? "—" : formatDecimal(r.regular_avg_daily_units, 2)}</td>
                        <td className="num text-right font-semibold">
                          {r.event_type === "regular" ? (
                            <span className="font-normal text-ink-3">Référence</span>
                          ) : r.comparable_uplift_pct === null ? (
                            "Indisponible"
                          ) : (
                            <span className={r.comparable_uplift_pct >= 0 ? "text-indigo-strong" : "text-ink-2"}>{formatSignedRatio(r.comparable_uplift_pct)}</span>
                          )}
                        </td>
                        <td className="num whitespace-nowrap text-right">{formatCurrency(r.raw_revenue_total, r.currency)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      )}

      <Panel
        title="Produits leaders par saison"
        subtitle="Classement de l'espace par moyenne journalière de ventes, calculé séparément pour chaque saison (tous sites)."
      >
        {rankings.error ? (
          <ErrorState status={rankings.error.status} message={rankings.error.message} onRetry={rankings.reload} />
        ) : !rankings.data ? (
          <LoadingBlock className="h-[240px] border-0 shadow-none" />
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
            {SEASON_ORDER.map((season) => {
              const list = rankings.data!.items.filter((r) => r.season_label === season).sort((a, b) => a.seasonal_rank - b.seasonal_rank).slice(0, 5);
              return (
                <div key={season} className="rounded-[14px] border border-line p-4">
                  <p className="text-[13px] font-bold text-midnight">{seasonLabel(season)}</p>
                  <ol className="mt-3 space-y-2">
                    {list.map((r) => (
                      <li key={r.product_id} className="flex items-center gap-2.5 text-[13px]">
                        <span className="num w-5 text-xs font-bold text-ink-3">{r.seasonal_rank}</span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-semibold text-ink">{r.product_id}</span>
                          <span className="block truncate text-[11px] text-ink-3">{categoryLabel(r.category_id)}</span>
                        </span>
                        <span className="num text-right text-xs text-ink-2" title="Moyenne journalière et indice saisonnier">
                          {formatDecimal(r.avg_daily_units, 1)} u/j
                          {r.seasonal_demand_index !== null && <span className="block font-semibold text-indigo-strong">{formatDecimal(r.seasonal_demand_index, 2)}×</span>}
                        </span>
                      </li>
                    ))}
                  </ol>
                </div>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}

const TYPE_ORDER: Record<string, number> = { commercial_event: 0, holiday: 1, regular: 2 };
function sortEvents(a: EventSalesRow, b: EventSalesRow) {
  return (
    (TYPE_ORDER[a.event_type] ?? 9) - (TYPE_ORDER[b.event_type] ?? 9) ||
    a.event_name.localeCompare(b.event_name) ||
    a.category_id.localeCompare(b.category_id) ||
    a.site_id.localeCompare(b.site_id)
  );
}
