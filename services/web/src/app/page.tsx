"use client";

import React, { useId, useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowDown, ArrowRight, ArrowUp, Boxes, CalendarDays, Database, Layers, PackageCheck, PackageX, ShoppingCart, Sparkles, TrendingUp, Zap } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { CHART, ChartFrame, axisProps, gridProps, tooltipContent } from "@/components/ui/charts";
import { ActiveFilters, ErrorState, FilterSelect, LoadingBlock, PageHeader, StatusPill, cx } from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatBusinessDate, formatDecimal, formatInt, formatMoneyAmount, formatMonth, formatRatePct, formatSignedRatio } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { allSitesLabel, authorizedSites, categoryLabel, eventNameLabel, siteLabel } from "@/lib/labels";
import type { EventSalesRow, ForecastDailyItem, ForecastDailyResponse, StockRiskRow } from "@/lib/types";

/**
 * Vue d'ensemble — follows the approved master dashboard reference (KPI row, two analytical panels, predictive synthesis).
 * Every figure comes from the authorised API for the active filters; nothing is illustrative.
 */
export default function DashboardPage() {
  const { session, selectedDataset } = useSession();
  const { businessDate, forecastMeta } = useWorkspace();
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const ds = selectedDataset || undefined;
  const params = { dataset: ds, site_id: siteId || undefined, category_id: categoryId || undefined };

  const filters = useApi((s) => apiClient.getFilters(ds, s), [ds], !!session);
  const overview = useApi((s) => apiClient.getDashboardOverview(params, s), [ds, siteId, categoryId], !!session);
  const trend = useApi((s) => apiClient.getInventoryTrend(params, s), [ds, siteId, categoryId], !!session);
  // Full event population for the active filters (the overview payload only carries a 10-row extract).
  const eventsAll = useApi(
    (s) => apiClient.getEvents({ dataset: ds, site_id: siteId || undefined, category_id: categoryId || undefined, limit: 200, offset: 0 }, s),
    [ds, siteId, categoryId],
    !!session
  );
  // Predictive synthesis: forecast marts are site-scoped (no category dimension).
  const origin = forecastMeta?.latest_complete_origins?.[0] ?? "";
  const weeklyFc = useApi(
    (s) => apiClient.getForecastsWeekly({ dataset: ds, site_id: siteId || undefined, forecast_origin: origin, limit: 200 }, s),
    [ds, siteId, origin],
    !!session && !!origin
  );
  const dailyFc = useApi((s) => fetchAllDaily(ds, siteId || undefined, origin, s), [ds, siteId, origin], !!session && !!origin);
  const seasonalFc = useApi((s) => apiClient.getForecastsSeasonal({ dataset: ds, site_id: siteId || undefined, limit: 200 }, s), [ds, siteId], !!session);
  const pending = useApi((s) => apiClient.listDecisions({ status: "pending_human_approval", limit: 1 }, s), [], !!session);
  const scope = usePageReveal(!!overview.data);

  const o = overview.data;
  const months = trend.data?.items ?? [];

  const siteOptions = authorizedSites(session?.sites, filters.data?.sites).map((s) => ({ value: s, label: siteLabel(s) }));
  const catOptions = (filters.data?.categories ?? []).map((c) => ({ value: c, label: categoryLabel(c) }));
  const chips = [
    ...(siteId ? [{ key: "site", label: siteLabel(siteId), onClear: () => setSiteId("") }] : []),
    ...(categoryId ? [{ key: "cat", label: categoryLabel(categoryId), onClear: () => setCategoryId("") }] : []),
  ];

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="PILOTAGE ANALYTIQUE"
        title="Vue d'ensemble"
        description="Intelligence des stocks : suivi, risques, performances et prévisions."
        actions={
          <div className="flex flex-wrap items-end gap-3">
            <FilterSelect label="Site" value={siteId} onChange={setSiteId} options={siteOptions} allLabel={allSitesLabel(session?.sites, "Tous les sites autorisés")} />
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

      {overview.error ? (
        <ErrorState status={overview.error.status} message={overview.error.message} onRetry={overview.reload} />
      ) : !o ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[0, 1, 2, 3].map((i) => (
              <LoadingBlock key={i} className="h-[136px]" />
            ))}
          </div>
          <LoadingBlock className="h-[372px]" label="Chargement de la vue d'ensemble" />
        </div>
      ) : (
        <div aria-busy={overview.loading} className={cx("space-y-6 transition-opacity", overview.loading && "opacity-60")}>
          {/* KPI row — aggregate over the full filtered population; sparkline + delta from the monthly trend. */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiTile
              tone="critical"
              icon={<AlertTriangle className="h-[22px] w-[22px]" strokeWidth={1.9} aria-hidden />}
              label="Taux de rupture agrégé"
              value={formatRatePct(o.aggregate_stockout_rate)}
              series={months.map((m) => m.stockout_rate)}
              delta={monthDelta(months, (m) => m.stockout_rate, "lower")}
              help="Jours en rupture / jours-SKU observés, sur toute la population filtrée."
            />
            <KpiTile
              tone="warning"
              icon={<Boxes className="h-[22px] w-[22px]" strokeWidth={1.9} aria-hidden />}
              label="Taux de surstock agrégé"
              value={formatRatePct(o.aggregate_overstock_rate)}
              series={months.map((m) => m.overstock_rate)}
              delta={monthDelta(months, (m) => m.overstock_rate, "lower")}
              help="Jours en surstock / jours-SKU observés, sur toute la population filtrée."
            />
            <KpiTile
              tone="healthy"
              icon={<Layers className="h-[22px] w-[22px]" strokeWidth={1.9} aria-hidden />}
              label="Disponibilité"
              value={formatRatePct(o.aggregate_availability_rate)}
              series={months.map((m) => m.availability_rate)}
              delta={monthDelta(months, (m) => m.availability_rate, "higher")}
              help={`${formatInt(o.observed_sku_days)} jours-SKU observés · complétude ${formatRatePct(o.completeness_rate, 1)}.`}
            />
            <KpiTile
              tone="brand"
              icon={<Database className="h-[22px] w-[22px]" strokeWidth={1.9} aria-hidden />}
              label="Stock immobilisé"
              value={formatMoneyAmount(o.total_immobilized_value_overstock)}
              unit={o.currency}
              note="Valorisé au coût d'acquisition"
              help={`Surstock valorisé au coût · stock moyen ${formatMoneyAmount(o.total_avg_inventory_value_at_cost)} ${o.currency}.`}
            />
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <StockoutLeaders rows={o.top_stockout_products} />
            <EventUplift
              loading={!eventsAll.data && !eventsAll.error}
              error={eventsAll.error}
              onRetry={eventsAll.reload}
              rows={eventsAll.data?.items ?? []}
              total={eventsAll.data?.pagination.total_count ?? 0}
              simulatedCalendar={o.calendar_source_type === "simulated"}
            />
          </div>

          <ForecastSynthesis
            origin={origin}
            siteId={siteId}
            weekly={weeklyFc.data?.items}
            weeklyError={!!weeklyFc.error}
            daily={dailyFc.data}
            seasonal={seasonalFc.data}
            seasonalError={!!seasonalFc.error}
            pendingCount={pending.data?.total_count}
            target={forecastMeta?.experimental_assumptions?.p01_target}
          />
        </div>
      )}

      <DataContext
        provenance={overview.error ? null : (o ?? undefined)}
        scope={scopeLabel(session, siteId, categoryId ? categoryLabel(categoryId) : undefined)}
        businessDate={businessDate ? formatBusinessDate(businessDate) : undefined}
      />
    </div>
  );
}

/** Pages through the daily forecast mart (API max 200 rows) so the curve covers the complete population. */
async function fetchAllDaily(dataset: string | undefined, site: string | undefined, origin: string, signal: AbortSignal): Promise<ForecastDailyResponse> {
  const items: ForecastDailyItem[] = [];
  let first: ForecastDailyResponse | null = null;
  for (let offset = 0; offset < 5000; offset += 200) {
    const page = await apiClient.getForecastsDaily({ dataset, site_id: site, forecast_origin: origin, limit: 200, offset }, signal);
    first ??= page;
    items.push(...page.items);
    if (items.length >= page.total_count || page.items.length === 0) break;
  }
  return { ...(first as ForecastDailyResponse), items, limit: items.length, offset: 0 };
}

/* ------------------------------------------------------------------ KPI */

type KpiTone = "critical" | "warning" | "healthy" | "brand";
const TONE: Record<KpiTone, { tile: string; stroke: string }> = {
  critical: { tile: "bg-critical-soft text-critical", stroke: CHART.stockout },
  warning: { tile: "bg-warning-soft text-warning", stroke: CHART.overstock },
  healthy: { tile: "bg-healthy-soft text-healthy", stroke: CHART.healthy },
  brand: { tile: "bg-lavender text-indigo", stroke: CHART.indigo },
};

type Delta = { text: string; title: string; good: boolean | null } | null;

/** Last observed month vs the month before, in percentage points (labelled as such — not the aggregate period). */
function monthDelta<T extends { period_month: string }>(rows: T[], pick: (r: T) => number | null, better: "lower" | "higher"): Delta {
  const valid = rows.filter((r) => pick(r) !== null);
  if (valid.length < 2) return null;
  const last = valid[valid.length - 1];
  const prev = valid[valid.length - 2];
  const d = ((pick(last) as number) - (pick(prev) as number)) * 100;
  const sign = d > 0 ? "+" : d < 0 ? "−" : "±";
  const good = Math.abs(d) < 0.005 ? null : better === "lower" ? d < 0 : d > 0;
  return {
    text: `${sign}${formatDecimal(Math.abs(d), 2)} pt vs mois préc.`,
    title: `${formatMonth(last.period_month)} comparé à ${formatMonth(prev.period_month)}`,
    good,
  };
}

function KpiTile({
  tone,
  icon,
  label,
  value,
  unit,
  series,
  delta,
  note,
  help,
}: {
  tone: KpiTone;
  icon: React.ReactNode;
  label: string;
  value: string;
  unit?: string;
  series?: Array<number | null>;
  delta?: Delta;
  note?: string;
  help: string;
}) {
  return (
    <div data-reveal className="panel relative min-w-0 overflow-hidden px-5 pb-4 pt-5" title={help}>
      <div className="flex items-start gap-4">
        <span aria-hidden className={cx("flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl", TONE[tone].tile)}>
          {icon}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13.5px] font-semibold text-ink-2">{label}</p>
          <span className="sr-only">{help}</span>
          <p className="num mt-1 whitespace-nowrap text-[28px] font-extrabold leading-tight tracking-[-0.03em] text-midnight 2xl:text-[30px]">
            {value}
            {unit ? <span className="ml-1.5 text-[0.62em] font-extrabold tracking-[-0.01em]">{unit}</span> : null}
          </p>
        </div>
      </div>
      <div className="mt-3 flex min-h-[34px] items-end justify-between gap-2">
        {delta ? (
          <span
            title={delta.title}
            className={cx(
              "num inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-semibold",
              delta.good === null ? "bg-sunken text-ink-2" : delta.good ? "bg-healthy-soft text-healthy-ink" : "bg-critical-soft text-critical-ink"
            )}
          >
            {delta.text.startsWith("−") ? <ArrowDown className="h-3 w-3" aria-hidden /> : delta.text.startsWith("+") ? <ArrowUp className="h-3 w-3" aria-hidden /> : null}
            {delta.text}
            <span className="sr-only"> ({delta.title})</span>
          </span>
        ) : note ? (
          <span className="inline-flex whitespace-nowrap rounded-full bg-sunken px-3 py-1 text-[11.5px] font-semibold text-ink-2">{note}</span>
        ) : (
          <span />
        )}
        {series && series.filter((v) => v !== null).length > 1 ? <Sparkline values={series} color={TONE[tone].stroke} label={`Évolution mensuelle : ${label}`} /> : null}
      </div>
    </div>
  );
}

function Sparkline({ values, color, label }: { values: Array<number | null>; color: string; label: string }) {
  const id = useId().replace(/:/g, "");
  const pts = values.slice(-12).map((v, i) => ({ i, v })).filter((p): p is { i: number; v: number } => p.v !== null);
  const W = 92;
  const H = 34;
  const n = Math.max(1, Math.min(12, values.length) - 1);
  const min = Math.min(...pts.map((p) => p.v));
  const max = Math.max(...pts.map((p) => p.v));
  const span = max - min || 1;
  const xy = pts.map((p) => [(p.i / n) * W, H - 3 - ((p.v - min) / span) * (H - 8)] as const);
  const line = xy.map(([x, y], k) => `${k ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const area = `${line} L${xy[xy.length - 1][0].toFixed(1)} ${H} L${xy[0][0].toFixed(1)} ${H} Z`;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={`${label} (12 derniers mois)`} className="shrink-0 overflow-visible">
      <defs>
        <linearGradient id={`sp-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.22" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#sp-${id})`} />
      <path d={line} fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/* ------------------------------------------------------- Stockout leaders */

function PanelIcon({ children }: { children: React.ReactNode }) {
  return (
    <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-lavender text-indigo">
      {children}
    </span>
  );
}

function DetailLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="inline-flex min-h-9 items-center gap-1.5 whitespace-nowrap text-[13px] font-bold text-indigo-strong hover:underline">
      {children} <ArrowRight className="h-4 w-4" aria-hidden />
    </Link>
  );
}

function DashPanel({ icon, title, subtitle, action, children }: { icon: React.ReactNode; title: string; subtitle: React.ReactNode; action: React.ReactNode; children: React.ReactNode }) {
  const hid = useId();
  return (
    <section data-reveal aria-labelledby={hid} className="panel flex min-w-0 flex-col px-5 pb-5 pt-5 sm:px-6">
      <div className="flex items-start gap-3">
        <PanelIcon>{icon}</PanelIcon>
        <div className="min-w-0 flex-1">
          <h2 id={hid} className="text-[16px] font-bold leading-tight tracking-[-0.015em] text-midnight">
            {title}
          </h2>
          <p className="mt-1 text-[12.5px] leading-snug text-ink-3">{subtitle}</p>
        </div>
        <div className="shrink-0">{action}</div>
      </div>
      <div className="mt-4 flex min-h-0 flex-1 flex-col">{children}</div>
    </section>
  );
}

/** Ranks come from the gold mart and are computed per site: bars are grouped by site and never re-ranked across sites. */
function StockoutLeaders({ rows }: { rows: StockRiskRow[] }) {
  const bySite = new Map<string, StockRiskRow[]>();
  for (const r of rows) bySite.set(r.site_id, [...(bySite.get(r.site_id) ?? []), r]);
  const groups = Array.from(bySite.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([site, list]) => [site, list.slice().sort((a, b) => a.stockout_rank - b.stockout_rank).slice(0, 3)] as const);
  const shown = groups.flatMap(([, l]) => l);
  const maxRate = Math.max(0.0001, ...shown.map((r) => r.stockout_rate));
  const step = niceStep(maxRate * 100);
  const axisMax = Math.ceil((maxRate * 100) / step) * step;
  const ticks = Array.from({ length: Math.round(axisMax / step) + 1 }, (_, i) => i * step);

  return (
    <DashPanel
      icon={<PackageX className="h-5 w-5" strokeWidth={1.8} />}
      title="Produits les plus exposés aux ruptures"
      subtitle="Taux de rupture observé · top 3 par site (rang calculé séparément pour chaque site)"
      action={<DetailLink href="/ruptures-surstocks">Détails</DetailLink>}
    >
      {shown.length === 0 ? (
        <p className="text-sm text-ink-3">Aucun produit en rupture sur ce périmètre.</p>
      ) : (
        <div className="flex flex-1 flex-col justify-between">
          <ul className="space-y-2.5" aria-label="Taux de rupture des produits les plus exposés, par site">
            {groups.map(([site, list]) =>
              list.map((r, k) => (
                <li key={`${site}-${r.product_id}`} className={cx("grid grid-cols-[108px_minmax(0,1fr)] items-center gap-3", k === 0 && site !== groups[0][0] && "mt-4 border-t border-line pt-4")}>
                  <span className="min-w-0 text-right leading-tight">
                    <span className="block text-[12.5px] font-bold text-midnight">
                      <span className="mr-1 text-[11px] font-semibold text-ink-3">#{r.stockout_rank}</span>
                      {r.product_id}
                    </span>
                    <span className="block truncate text-[11px] text-ink-3">{siteLabel(r.site_id)}</span>
                  </span>
                  <span className="flex min-w-0 items-center gap-2.5">
                    <span className="relative h-[22px] min-w-0 flex-1">
                      <span
                        data-bar
                        className="absolute inset-y-0 left-0 rounded-r-[7px] rounded-l-[3px] bg-[linear-gradient(90deg,#b9a4fb_0%,#7b5cf2_55%,#5a33e3_100%)]"
                        style={{ width: `${((r.stockout_rate * 100) / axisMax) * 100}%` }}
                      />
                    </span>
                    <span className="num w-[52px] shrink-0 text-[12.5px] font-bold text-midnight">{formatRatePct(r.stockout_rate, 1)}</span>
                  </span>
                </li>
              ))
            )}
          </ul>
          <div aria-hidden className="mt-3 grid grid-cols-[108px_minmax(0,1fr)] gap-3">
            <span />
            <span className="relative mr-[62px] h-5 border-t border-line">
              {ticks.map((t) => (
                <span key={t} className="num absolute top-1 -translate-x-1/2 whitespace-nowrap text-[11px] text-ink-3" style={{ left: `${(t / axisMax) * 100}%` }}>
                  {formatDecimal(t, 1).replace(/,0$/, "")} %
                </span>
              ))}
            </span>
          </div>
        </div>
      )}
    </DashPanel>
  );
}

function niceStep(max: number) {
  const raw = max / 4;
  const mag = 10 ** Math.floor(Math.log10(raw || 1));
  const n = raw / mag;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
}

/* --------------------------------------------------------- Event uplift */

/**
 * Event uplift for the filtered scope, from the COMPLETE event population (site × category × event rows):
 * Σ event-day average units ÷ Σ comparable regular-day average units − 1, over rows with a regular reference.
 */
function aggregateEvents(rows: EventSalesRow[]) {
  const acc = new Map<string, { ev: number; reg: number; n: number }>();
  for (const r of rows) {
    if (r.event_type === "regular" || r.regular_avg_daily_units === null || r.regular_avg_daily_units <= 0) continue;
    const a = acc.get(r.event_name) ?? { ev: 0, reg: 0, n: 0 };
    a.ev += r.avg_daily_units;
    a.reg += r.regular_avg_daily_units;
    a.n += 1;
    acc.set(r.event_name, a);
  }
  return Array.from(acc.entries())
    .map(([name, a]) => ({ name, label: eventNameLabel(name), uplift: a.ev / a.reg - 1, pct: (a.ev / a.reg - 1) * 100, n: a.n }))
    .sort((x, y) => y.uplift - x.uplift);
}

function EventUplift({
  loading,
  error,
  onRetry,
  rows,
  total,
  simulatedCalendar,
}: {
  loading: boolean;
  error: { status?: number; message: string } | null | undefined;
  onRetry: () => void;
  rows: EventSalesRow[];
  total: number;
  simulatedCalendar: boolean;
}) {
  const data = useMemo(() => aggregateEvents(rows), [rows]);
  const complete = rows.length >= total;
  return (
    <DashPanel
      icon={<CalendarDays className="h-5 w-5" strokeWidth={1.8} />}
      title="Saisonnalité & événements observés"
      subtitle={`Écart vs jours réguliers · association observée${simulatedCalendar ? " · calendrier simulé" : ""}`}
      action={<DetailLink href="/saisonnalite-evenements">Détails</DetailLink>}
    >
      {error ? (
        <ErrorState status={error.status} message={error.message} onRetry={onRetry} />
      ) : loading ? (
        <LoadingBlock className="h-[268px] border-0 shadow-none" />
      ) : data.length === 0 ? (
        <p className="text-sm text-ink-3">Aucune association événementielle comparable pour ce périmètre.</p>
      ) : (
        <>
          <ChartFrame
            caption="Écart des ventes moyennes journalières pendant chaque événement, par rapport aux jours réguliers comparables"
            height={268}
            table={{
              columns: ["Événement", "Écart observé", "Combinaisons site × catégorie"],
              rows: data.map((d) => [d.label, formatSignedRatio(d.uplift), formatInt(d.n)]),
            }}
          >
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 20, right: 8, left: 26, bottom: 0 }}>
                <defs>
                  <linearGradient id="evbar" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#7b5cf2" />
                    <stop offset="1" stopColor="#a48bfa" />
                  </linearGradient>
                </defs>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="label" {...axisProps} interval={0} angle={-30} textAnchor="end" height={78} tick={{ ...axisProps.tick, fontSize: 10.5 }} tickFormatter={(l: string) => (l.length > 18 ? `${l.slice(0, 17)}…` : l)} />
                <YAxis {...axisProps} width={44} tickFormatter={(v: number) => `${Math.round(v)}\u202f%`} />
                <Tooltip
                  cursor={{ fill: "rgba(96,53,231,0.06)" }}
                  content={tooltipContent(
                    (p) => [{ label: "Écart observé", value: formatSignedRatio(Number(p[0]?.value ?? 0) / 100) }],
                    (l) => String(l)
                  )}
                />
                <Bar dataKey="pct" radius={[8, 8, 2, 2]} isAnimationActive={false} maxBarSize={46}>
                  {data.map((d) => (
                    <Cell key={d.name} fill={d.pct >= 0 ? "url(#evbar)" : CHART.muted} />
                  ))}
                  <LabelList dataKey="pct" position="top" formatter={(v: unknown) => `${Number(v) >= 0 ? "+" : "−"}${Math.abs(Math.round(Number(v)))}\u202f%`} style={{ fill: CHART.midnight, fontSize: 10.5, fontWeight: 700 }} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </ChartFrame>
          <p className="mt-1 text-[11.5px] leading-snug text-ink-3">
            Écart agrégé sur {formatInt(rows.length)} combinaisons site × catégorie × événement{complete ? "" : ` (sur ${formatInt(total)} — population partielle)`}. Une association n&apos;établit
            pas de causalité.
          </p>
        </>
      )}
    </DashPanel>
  );
}

/* ---------------------------------------------------- Predictive synthesis */

function ForecastSynthesis({
  origin,
  siteId,
  weekly,
  weeklyError,
  daily,
  seasonal,
  seasonalError,
  pendingCount,
  target,
}: {
  origin: string;
  siteId: string;
  weekly: import("@/lib/types").ForecastWeeklyItem[] | undefined;
  weeklyError: boolean;
  daily: ForecastDailyResponse | null | undefined;
  seasonal: import("@/lib/types").ForecastSeasonalResponse | null | undefined;
  seasonalError: boolean;
  pendingCount: number | undefined;
  target: string | undefined;
}) {
  const complete = (weekly ?? []).filter((w) => w.horizon_days_present >= w.horizon_days);
  const total7d = complete.reduce((s, w) => s + w.predicted_7d_quantity, 0);
  const increases = (seasonal?.items ?? []).filter((r) => r.regression_derived_increase_flag).length;
  const threshold = Math.round((seasonal?.experimental_threshold_pct ?? 0.2) * 100);
  const curve = useMemo(() => {
    // Same population as the 7-day total: only series whose 7 horizon days are all present.
    const keep = new Set(complete.map((w) => `${w.site_id}|${w.product_id}`));
    const byDay = new Map<number, { date: string; q: number }>();
    for (const r of daily?.items ?? []) {
      if (!keep.has(`${r.site_id}|${r.product_id}`)) continue;
      const cur = byDay.get(r.horizon_day) ?? { date: r.target_date, q: 0 };
      cur.q += r.predicted_quantity;
      byDay.set(r.horizon_day, cur);
    }
    return Array.from(byDay.entries())
      .sort(([a], [b]) => a - b)
      .map(([d, v]) => ({ day: d, ...v }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [daily, weekly]);

  return (
    <section data-reveal aria-labelledby="synth-title" className="panel diffuse relative overflow-hidden p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <PanelIcon>
          <Zap className="h-5 w-5" strokeWidth={1.8} />
        </PanelIcon>
        <div className="min-w-0">
          <h2 id="synth-title" className="text-[17px] font-bold tracking-[-0.01em] text-midnight">
            Synthèse prévisionnelle
          </h2>
          <p className="mt-0.5 text-[13px] text-ink-3">
            Projection des ventes à court terme et des hausses saisonnières{siteId ? ` · ${siteLabel(siteId)}` : " · sites autorisés"} — aucune commande n&apos;est passée automatiquement.
          </p>
        </div>
      </div>

      <div className="mt-5 grid items-center gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(180px,250px)_auto]">
        <div className="grid gap-4 sm:grid-cols-3 sm:divide-x sm:divide-line">
          <SynthMetric
            icon={<TrendingUp className="h-5 w-5" strokeWidth={1.8} />}
            label="Prochains 7 jours"
            value={weekly ? `${formatDecimal(total7d, 1)} u` : weeklyError ? "—" : "…"}
            caption={weekly ? `ventes prévues sur ${formatInt(complete.length)} séries complètes · origine ${formatBusinessDate(origin)}` : "ventes prévues"}
          />
          <SynthMetric
            icon={<Sparkles className="h-5 w-5" strokeWidth={1.8} />}
            label="Prochaine saison"
            value={seasonal ? `${formatInt(increases)} / ${formatInt(seasonal.total_count)}` : seasonalError ? "—" : "…"}
            caption={`séries produit-site en hausse ≥ +${threshold} % (seuil expérimental)`}
          />
          <SynthMetric
            icon={<ShoppingCart className="h-5 w-5" strokeWidth={1.8} />}
            label="Réapprovisionnement"
            value={pendingCount === undefined ? "…" : formatInt(pendingCount)}
            caption={pendingCount === 1 ? "décision en attente de validation" : "décisions en attente de validation"}
          />
        </div>

        <ForecastCurve points={curve} />

        <div className="flex flex-col gap-2 xl:items-end">
          <Link
            href="/previsions"
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[linear-gradient(135deg,#5a35e0_0%,#3f1fb8_100%)] px-5 text-[14px] font-semibold text-white shadow-[0_12px_24px_-12px_rgba(75,37,200,0.8)] transition-transform hover:-translate-y-0.5"
          >
            Voir les prévisions <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        </div>
      </div>

      <div className="mt-4 flex flex-col gap-2 border-t border-line pt-3 text-[12px] leading-snug text-ink-3 lg:flex-row lg:items-center lg:justify-between">
        {target ? (
          <p className="flex items-start gap-2">
            <StatusPill tone="warning">Cible</StatusPill>
            <span>Les prévisions portent sur les ventes observées, censurées par les ruptures ({target}).</span>
          </p>
        ) : (
          <span />
        )}
        <Link href="/reapprovisionnement" className="inline-flex min-h-9 shrink-0 items-center gap-1.5 text-[12.5px] font-semibold text-indigo-strong hover:underline">
          <PackageCheck className="h-4 w-4" aria-hidden /> Préparer un réapprovisionnement
        </Link>
      </div>
    </section>
  );
}

function SynthMetric({ icon, label, value, caption }: { icon: React.ReactNode; label: string; value: string; caption: string }) {
  return (
    <div className="flex min-w-0 items-start gap-3 sm:px-4 sm:first:pl-0">
      <span aria-hidden className="mt-0.5 text-ink-2">
        {icon}
      </span>
      <div className="min-w-0">
        <p className="text-[13px] font-semibold text-ink-2">{label}</p>
        <p className="num mt-1 text-[24px] font-extrabold leading-none tracking-[-0.02em] text-midnight">{value}</p>
        <p className="mt-1.5 text-[12px] leading-snug text-ink-3">{caption}</p>
      </div>
    </div>
  );
}

/** Real daily forecast curve (sum over the authorised series, J+1 → J+7), drawn as a soft line like the reference. */
function ForecastCurve({ points }: { points: Array<{ day: number; date: string; q: number }> }) {
  const id = useId().replace(/:/g, "");
  if (points.length < 2) return <div aria-hidden className="hidden h-[72px] xl:block" />;
  const W = 300;
  const H = 72;
  const min = Math.min(...points.map((p) => p.q));
  const max = Math.max(...points.map((p) => p.q));
  const span = max - min || 1;
  const xy = points.map((p, i) => [(i / (points.length - 1)) * W, H - 8 - ((p.q - min) / span) * (H - 20)] as const);
  // Monotone cubic-ish smoothing via midpoints (visual only; the data table lists the exact values).
  let d = `M${xy[0][0]} ${xy[0][1]}`;
  for (let i = 1; i < xy.length; i++) {
    const [x0, y0] = xy[i - 1];
    const [x1, y1] = xy[i];
    const mx = (x0 + x1) / 2;
    d += ` C${mx} ${y0} ${mx} ${y1} ${x1} ${y1}`;
  }
  const peak = xy.reduce((m, p, i) => (points[i].q === max ? i : m), 0);
  const summary = points.map((p) => `J+${p.day} ${formatDecimal(p.q, 1)} u`).join(", ");
  return (
    <figure className="m-0 hidden min-w-0 xl:block">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-[72px] w-full overflow-visible" role="img" aria-label={`Ventes prévues par jour, sites autorisés : ${summary}`}>
        <defs>
          <linearGradient id={`fc-${id}`} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#c4b5fd" />
            <stop offset="1" stopColor="#5a35e0" />
          </linearGradient>
          <linearGradient id={`fa-${id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#7b5cf2" stopOpacity="0.16" />
            <stop offset="1" stopColor="#7b5cf2" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={`${d} L${W} ${H} L0 ${H} Z`} fill={`url(#fa-${id})`} />
        <path d={d} fill="none" stroke={`url(#fc-${id})`} strokeWidth={2.5} strokeLinecap="round" />
        <circle cx={xy[peak][0]} cy={xy[peak][1]} r={5} fill="#5a35e0" stroke="#fff" strokeWidth={2} />
      </svg>
      <figcaption className="mt-1 flex justify-between text-[10.5px] text-ink-3">
        <span>J+1</span>
        <span>Ventes prévues / jour</span>
        <span>J+{points[points.length - 1].day}</span>
      </figcaption>
    </figure>
  );
}
