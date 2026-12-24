"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { useSession } from "@/components/SessionContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { Drawer } from "@/components/ui/overlays";
import {
  ActiveFilters,
  EmptyState,
  ErrorState,
  FilterSelect,
  KeyValue,
  LoadingBlock,
  Metric,
  PageHeader,
  Pagination,
  Panel,
  RatioBar,
  SegmentedControl,
  SortHeader,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import {
  formatCurrency,
  formatDecimal,
  formatInt,
  formatMonth,
  formatRatePct,
  formatTurnover,
} from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { allSitesLabel, authorizedSites, categoryLabel, siteLabel } from "@/lib/labels";
import { refreshCue } from "@/lib/motion";
import type { InventoryPeriodRow, InventorySortKey } from "@/lib/types";

const PAGE = 25;

export default function StocksPage() {
  const { session, selectedDataset } = useSession();
  const ds = selectedDataset || undefined;
  const [offset, setOffset] = useState(0);
  // Every filter/sort change returns to the first page in the same render (one request, not two).
  const [siteId, setSiteIdRaw] = useState("");
  const [categoryId, setCategoryIdRaw] = useState("");
  // Deep link from the global header search (?produit=SKU_xxx) — still validated against authorised products by the API.
  const initialProduct = typeof window !== "undefined" ? (new URLSearchParams(window.location.search).get("produit") ?? "") : "";
  const [productId, setProductIdRaw] = useState(initialProduct);
  const [search, setSearch] = useState(initialProduct);
  const [monthFrom, setMonthFromRaw] = useState("");
  const [monthTo, setMonthToRaw] = useState("");
  const [sortBy, setSortByRaw] = useState<InventorySortKey>("period_month");
  const [sortDir, setSortDirRaw] = useState<"asc" | "desc">("desc");
  const withReset = <T,>(fn: React.Dispatch<React.SetStateAction<T>>) => (v: React.SetStateAction<T>) => {
    setOffset(0);
    fn(v);
  };
  const setSiteId = withReset(setSiteIdRaw);
  const setCategoryId = withReset(setCategoryIdRaw);
  const setProductId = withReset(setProductIdRaw);
  const setMonthFrom = withReset(setMonthFromRaw);
  const setMonthTo = withReset(setMonthToRaw);
  const setSortBy = withReset(setSortByRaw);
  const setSortDir = withReset(setSortDirRaw);
  const [density, setDensity] = useState<"comfortable" | "compact">("comfortable");
  const [detail, setDetail] = useState<InventoryPeriodRow | null>(null);
  const tableRef = React.useRef<HTMLDivElement>(null);

  const rangeInvalid = !!monthFrom && !!monthTo && monthFrom > monthTo;
  const common = {
    dataset: ds,
    site_id: siteId || undefined,
    category_id: categoryId || undefined,
    month_from: monthFrom || undefined,
    month_to: monthTo || undefined,
  };

  const filters = useApi((s) => apiClient.getFilters(ds, s), [ds], !!session);
  const metrics = useApi(
    (s) =>
      apiClient.getInventoryMetrics(
        { ...common, product_id: productId || undefined, limit: PAGE, offset, sort_by: sortBy, sort_dir: sortDir },
        s
      ),
    [ds, siteId, categoryId, productId, monthFrom, monthTo, sortBy, sortDir, offset],
    !!session && !rangeInvalid
  );
  const trend = useApi((s) => apiClient.getInventoryTrend(common, s), [ds, siteId, categoryId, monthFrom, monthTo], !!session && !rangeInvalid);
  const scope = usePageReveal(!!metrics.data);

  useEffect(() => {
    if (metrics.data) refreshCue(tableRef.current);
  }, [metrics.data]);

  const products = filters.data?.products ?? [];
  const months = filters.data?.period_months ?? [];

  const applySearch = (value: string) => {
    const v = value.trim().toUpperCase();
    if (!v) {
      setProductId("");
      return;
    }
    const exact = products.find((p) => p.toUpperCase() === v);
    if (exact) setProductId(exact);
  };

  // Totals over the whole filtered population, from the server's monthly aggregates (ratio of sums).
  const totals = useMemo(() => {
    const items = trend.data?.items ?? [];
    if (!items.length) return null;
    const sum = (f: (i: (typeof items)[number]) => number) => items.reduce((a, i) => a + f(i), 0);
    const observed = sum((i) => i.observed_sku_days);
    return {
      observed,
      total: sum((i) => i.total_sku_days),
      stockout: observed ? sum((i) => i.stockout_days) / observed : null,
      overstock: observed ? sum((i) => i.overstock_days) / observed : null,
      units: sum((i) => i.units_sold_total),
      last: items[items.length - 1],
      first: items[0],
    };
  }, [trend.data]);

  const onSort = (k: InventorySortKey) => {
    if (k === sortBy) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortBy(k);
      setSortDir(k === "product_id" || k === "site_id" ? "asc" : "desc");
    }
  };

  const chips = [
    ...(siteId ? [{ key: "site", label: siteLabel(siteId), onClear: () => setSiteId("") }] : []),
    ...(categoryId ? [{ key: "cat", label: categoryLabel(categoryId), onClear: () => setCategoryId("") }] : []),
    ...(productId ? [{ key: "prod", label: `Produit ${productId}`, onClear: () => { setProductId(""); setSearch(""); } }] : []),
    ...(monthFrom ? [{ key: "from", label: `Depuis ${formatMonth(monthFrom)}`, onClear: () => setMonthFrom("") }] : []),
    ...(monthTo ? [{ key: "to", label: `Jusqu'à ${formatMonth(monthTo)}`, onClear: () => setMonthTo("") }] : []),
  ];
  const clearAll = () => {
    setSiteId("");
    setCategoryId("");
    setProductId("");
    setSearch("");
    setMonthFrom("");
    setMonthTo("");
  };

  const sh = { current: sortBy, dir: sortDir, onSort };

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Analytique"
        code="A01"
        title="Gestion des stocks"
        description="Disponibilité, ruptures, surstocks et rotation par produit, site et mois."
      />

      <div data-reveal className="panel p-4 sm:p-5">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.4fr)_repeat(4,minmax(0,1fr))]">
          <div>
            <label htmlFor="stock-search" className="mb-1.5 block text-[12px] font-semibold text-ink-3">
              Produit
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-4" aria-hidden />
              <input
                id="stock-search"
                list="stock-products"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  applySearch(e.target.value);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") applySearch(search);
                }}
                placeholder="Rechercher un SKU"
                className="field pl-9"
                autoComplete="off"
              />
              <datalist id="stock-products">
                {products.map((p) => (
                  <option key={p} value={p} />
                ))}
              </datalist>
            </div>
          </div>
          <FilterSelect label="Site" value={siteId} onChange={setSiteId} allLabel={allSitesLabel(session?.sites)} options={authorizedSites(session?.sites, filters.data?.sites).map((s) => ({ value: s, label: siteLabel(s) }))} />
          <FilterSelect label="Catégorie" value={categoryId} onChange={setCategoryId} allLabel="Toutes" options={(filters.data?.categories ?? []).map((c) => ({ value: c, label: categoryLabel(c) }))} />
          <FilterSelect label="Du mois" value={monthFrom} onChange={setMonthFrom} allLabel="Début" options={months.map((m) => ({ value: m, label: formatMonth(m) }))} />
          <FilterSelect label="Au mois" value={monthTo} onChange={setMonthTo} allLabel="Fin" options={months.map((m) => ({ value: m, label: formatMonth(m) }))} />
        </div>
        {rangeInvalid && (
          <p role="alert" className="mt-3 text-[12.5px] font-semibold text-critical-ink">
            Le mois de début doit précéder le mois de fin.
          </p>
        )}
        <div className="mt-3">
          <ActiveFilters items={chips} onClearAll={clearAll} />
        </div>
      </div>

      <DataContext provenance={metrics.error ? null : (metrics.data ?? undefined)} scope={scopeLabel(session, siteId, categoryId ? categoryLabel(categoryId) : undefined)} />

      {/* Population summary */}
      <div data-reveal className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          { label: "Disponibilité", value: totals && totals.stockout !== null ? formatRatePct(1 - totals.stockout, 1) : "—", tone: "healthy" as const },
          { label: "Taux de rupture", value: totals ? formatRatePct(totals.stockout) : "—", tone: "critical" as const },
          { label: "Taux de surstock", value: totals ? formatRatePct(totals.overstock) : "—", tone: "warning" as const },
          { label: "Unités vendues", value: totals ? formatInt(totals.units) : "—", tone: undefined },
        ].map((m) => (
          <div key={m.label} className="panel p-4 sm:p-5">
            <Metric size="md" label={m.label} value={m.value} tone={m.tone} />
          </div>
        ))}
      </div>
      {totals && (
        <p className="-mt-3 text-xs text-ink-3">
          Population filtrée : {formatInt(totals.observed)} jours-SKU observés sur {formatInt(totals.total)}, de {formatMonth(totals.first.period_month)} à{" "}
          {formatMonth(totals.last.period_month)}. Indépendant de la page affichée ci-dessous.
        </p>
      )}

      <Panel
        title="Détail par produit, site et mois"
        subtitle="Cliquez sur une ligne pour consulter toutes les mesures."
        actions={
          <SegmentedControl
            ariaLabel="Densité du tableau"
            size="sm"
            value={density}
            onChange={setDensity}
            options={[
              { value: "comfortable", label: "Confortable" },
              { value: "compact", label: "Compacte" },
            ]}
          />
        }
        bodyClassName="p-0"
      >
        {metrics.error ? (
          <div className="p-5">
            <ErrorState status={metrics.error.status} message={metrics.error.message} onRetry={metrics.reload} />
          </div>
        ) : !metrics.data ? (
          <LoadingBlock className="m-5 h-[420px] border-0 shadow-none" />
        ) : metrics.data.items.length === 0 ? (
          <div className="p-5">
            <EmptyState title="Aucune ligne pour ces filtres" description="Élargissez la période ou retirez un filtre." />
          </div>
        ) : (
          <>
            <div ref={tableRef} aria-busy={metrics.loading} className={cx("scroll-area max-h-[620px] overflow-auto", metrics.loading && "opacity-60")}>
              <table className="data-table" data-density={density} data-stack="sortable">
                <caption className="sr-only">Mesures de stock par produit, site et mois, triées par {sortBy}</caption>
                <thead>
                  <tr>
                    <SortHeader label="Mois" sortKey="period_month" {...sh} />
                    <SortHeader label="Produit" sortKey="product_id" {...sh} />
                    <SortHeader label="Site" sortKey="site_id" {...sh} />
                    <SortHeader label="Disponibilité" sortKey="availability_rate" align="right" {...sh} />
                    <SortHeader label="Rupture" sortKey="stockout_rate" align="right" {...sh} />
                    <SortHeader label="Surstock" sortKey="overstock_rate" align="right" {...sh} />
                    <SortHeader label="Rotation" sortKey="inventory_turnover" align="right" {...sh} />
                    <SortHeader label="Stock moyen au coût" sortKey="avg_inventory_value_at_cost" align="right" {...sh} />
                    <SortHeader label="Unités vendues" sortKey="units_sold_total" align="right" {...sh} />
                    <SortHeader label="Complétude" sortKey="completeness_rate" align="right" {...sh} />
                  </tr>
                </thead>
                <tbody>
                  {metrics.data.items.map((r) => (
                    <tr
                      key={`${r.site_id}-${r.product_id}-${r.period_month}`}
                      className="cursor-pointer"
                      onClick={() => setDetail(r)}
                    >
                      <td data-label="Mois" className="whitespace-nowrap">{formatMonth(r.period_month, "short")}</td>
                      <td>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setDetail(r);
                          }}
                          className="text-left font-semibold text-ink hover:text-indigo focus-visible:text-indigo"
                        >
                          {r.product_id}
                        </button>
                        <span className="block text-[11.5px] text-ink-3">{categoryLabel(r.category_id)}</span>
                      </td>
                      <td data-label="Site" className="whitespace-nowrap">{siteLabel(r.site_id)}</td>
                      <td data-label="Disponibilité" className="num text-right">{formatRatePct(r.availability_rate, 1)}</td>
                      <td data-label="Rupture" className={cx("num text-right", r.stockout_rate > 0 && "font-semibold text-critical-ink")}>{formatRatePct(r.stockout_rate, 1)}</td>
                      <td data-label="Surstock" className={cx("num text-right", r.overstock_rate > 0 && "font-semibold text-warning-ink")}>{formatRatePct(r.overstock_rate, 1)}</td>
                      <td data-label="Rotation" className="num text-right">{formatTurnover(r.inventory_turnover, r.kpi_status)}</td>
                      <td data-label="Stock moyen au coût" className="num whitespace-nowrap text-right">{formatCurrency(r.avg_inventory_value_at_cost, r.currency)}</td>
                      <td data-label="Unités vendues" className="num text-right">{formatInt(r.units_sold_total)}</td>
                      <td data-label="Complétude" className="num text-right">{formatRatePct(r.completeness_rate, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination offset={offset} limit={PAGE} total={metrics.data.pagination.total_count} onChange={setOffset} noun="lignes" />
          </>
        )}
      </Panel>

      <Drawer
        open={!!detail}
        onClose={() => setDetail(null)}
        title={detail ? `${detail.product_id} · ${formatMonth(detail.period_month)}` : ""}
        subtitle={detail ? `${categoryLabel(detail.category_id)} · ${siteLabel(detail.site_id)}` : undefined}
      >
        {detail && <StockDetail row={detail} />}
      </Drawer>
    </div>
  );
}

function StockDetail({ row }: { row: InventoryPeriodRow }) {
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4">
        <Metric size="md" label="Disponibilité" value={formatRatePct(row.availability_rate, 1)} tone="healthy" />
        <Metric size="md" label="Couverture moyenne" value={formatDecimal(row.avg_coverage_days, 1)} unit="jours" />
      </div>
      <div className="space-y-3">
        <div>
          <div className="mb-1 flex justify-between text-xs">
            <span className="font-semibold text-ink-2">Jours en rupture</span>
            <span className="num text-ink-3">
              {formatInt(row.stockout_days)} / {formatInt(row.observed_days)} · {formatRatePct(row.stockout_rate, 1)}
            </span>
          </div>
          <RatioBar value={row.stockout_rate} max={1} tone="critical" label="Taux de rupture" />
        </div>
        <div>
          <div className="mb-1 flex justify-between text-xs">
            <span className="font-semibold text-ink-2">Jours en surstock</span>
            <span className="num text-ink-3">
              {formatInt(row.overstock_days)} / {formatInt(row.observed_days)} · {formatRatePct(row.overstock_rate, 1)}
            </span>
          </div>
          <RatioBar value={row.overstock_rate} max={1} tone="warning" label="Taux de surstock" />
        </div>
      </div>
      <KeyValue
        items={[
          { k: "Unités vendues", v: formatInt(row.units_sold_total) },
          { k: "Stock moyen", v: `${formatDecimal(row.avg_inventory_units, 1)} unités` },
          { k: "Rotation", v: formatTurnover(row.inventory_turnover, row.kpi_status) },
          { k: "Jours à stock nul en clôture", v: formatInt(row.zero_closing_days) },
          { k: "Stock moyen au coût", v: formatCurrency(row.avg_inventory_value_at_cost, row.currency) },
          { k: "Valeur immobilisée (surstock)", v: formatCurrency(row.immobilized_value_overstock, row.currency) },
          { k: "Jours observés", v: `${formatInt(row.observed_days)} / ${formatInt(row.total_days)}` },
          { k: "Jours manquants", v: formatInt(row.missing_days) },
        ]}
      />
      <div className="flex flex-wrap gap-2">
        <StatusPill tone={row.kpi_status === "ok" ? "healthy" : "neutral"}>Statut KPI : {row.kpi_status}</StatusPill>
        <StatusPill tone="brand">Complétude {formatRatePct(row.completeness_rate, 1)}</StatusPill>
      </div>
    </div>
  );
}
