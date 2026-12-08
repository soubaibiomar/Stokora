"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiClient, ApiClientError } from "@/lib/api-client";
import { formatCurrency, formatInt, formatRatePct, formatTurnover } from "@/lib/format";
import type { FilterMetadataResponse, InventoryMetricsResponse } from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, ProvenanceBar, SkeletonPanel } from "@/components/StatusStates";

const PAGE_SIZE = 25;

export default function GestionStocksPage() {
  const { session, selectedDataset } = useSession();
  const [filters, setFilters] = useState<FilterMetadataResponse | null>(null);
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [monthFrom, setMonthFrom] = useState("");
  const [monthTo, setMonthTo] = useState("");
  const [searchProduct, setSearchProduct] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<InventoryMetricsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    apiClient
      .getFilters(selectedDataset || undefined, ctrl.signal)
      .then((res) => setFilters(res))
      .catch(() => {});
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  const loadData = useCallback(() => {
    if (!session) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    const cleanSku = searchProduct.trim();
    apiClient
      .getInventoryMetrics(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          category_id: categoryId || undefined,
          product_id: cleanSku && /^[A-Za-z0-9_:-]{1,64}$/.test(cleanSku) ? cleanSku : undefined,
          month_from: monthFrom || undefined,
          month_to: monthTo || undefined,
          limit: PAGE_SIZE,
          offset,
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
          message: err instanceof Error ? err.message : "Erreur de chargement des métriques stock.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, categoryId, monthFrom, monthTo, searchProduct, offset]);

  useEffect(() => {
    return loadData();
  }, [loadData, reloadTick]);

  // Aggregate visible page rows by month (ratio of sums, never mean of ratios)
  const trendData = useMemo(() => {
    const byMonth = new Map<string, { obs: number; so: number; ov: number }>();
    for (const r of data?.items ?? []) {
      const cur = byMonth.get(r.period_month) ?? { obs: 0, so: 0, ov: 0 };
      cur.obs += r.observed_days;
      cur.so += r.stockout_days;
      cur.ov += r.overstock_days;
      byMonth.set(r.period_month, cur);
    }
    return Array.from(byMonth.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([month, v]) => ({
        month,
        rupturePct: v.obs > 0 ? Number(((v.so / v.obs) * 100).toFixed(2)) : 0,
        surstockPct: v.obs > 0 ? Number(((v.ov / v.obs) * 100).toFixed(2)) : 0,
      }));
  }, [data]);

  const totalCount = data?.pagination.total_count ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + PAGE_SIZE < totalCount;

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-blue)]">
          A01 · Suivi mensuel des stocks
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
          Gestion des stocks
        </h1>
        <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
          Indicateurs mensuels par produit et par site : disponibilité, rotation, complétude et valorisation au coût d&apos;acquisition.
        </p>
      </div>

      {/* Filter Bar */}
      <section aria-label="Filtres de gestion des stocks" className="stokora-card p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Site</span>
            <select
              value={siteId}
              onChange={(e) => {
                setSiteId(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs text-[var(--stokora-text)]"
            >
              <option value="">Tous les sites</option>
              {(filters?.sites ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Catégorie</span>
            <select
              value={categoryId}
              onChange={(e) => {
                setCategoryId(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs text-[var(--stokora-text)]"
            >
              <option value="">Toutes</option>
              {(filters?.categories ?? []).map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Mois début</span>
            <select
              value={monthFrom}
              onChange={(e) => {
                setMonthFrom(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs text-[var(--stokora-text)]"
            >
              <option value="">Début</option>
              {(filters?.period_months ?? []).map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Mois fin</span>
            <select
              value={monthTo}
              onChange={(e) => {
                setMonthTo(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs text-[var(--stokora-text)]"
            >
              <option value="">Fin</option>
              {(filters?.period_months ?? []).map((m) => (
                <option key={m} value={m}>{m}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Produit exact (ID)</span>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[var(--stokora-text-muted)]" />
              <input
                type="text"
                value={searchProduct}
                onChange={(e) => {
                  setSearchProduct(e.target.value);
                  setOffset(0);
                }}
                placeholder="ex. SKU_001"
                className="w-full rounded-xl border border-[var(--stokora-border-strong)] bg-white py-2 pl-8 pr-3 text-xs text-[var(--stokora-text)]"
              />
            </div>
          </label>
        </div>
      </section>

      <ProvenanceBar provenance={data} />

      {error ? (
        <ErrorBanner status={error.status} message={error.message} onRetry={() => setReloadTick((t) => t + 1)} />
      ) : null}

      {loading && !data ? (
        <SkeletonPanel heightClass="h-80" />
      ) : data && data.items.length === 0 ? (
        <EmptyState
          title="Aucune ligne d'inventaire"
          description="Aucun enregistrement mensuel ne correspond à ces critères."
        />
      ) : data ? (
        <MotionSection triggerKey={`${data.snapshot_id}-${offset}-${siteId}-${categoryId}`} className="space-y-6">
          {trendData.length > 1 ? (
            <section data-animate="item" className="stokora-card p-5">
              <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
                Évolution mensuelle des taux de rupture et surstock (page courante)
              </h2>
              <div className="mt-4 h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trendData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E7F2" />
                    <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#525E7A" }} />
                    <YAxis unit="%" tick={{ fontSize: 11, fill: "#525E7A" }} />
                    <Tooltip formatter={(v) => `${v} %`} />
                    <Legend />
                    <Line type="monotone" dataKey="rupturePct" name="Taux de rupture (%)" stroke="#D93848" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                    <Line type="monotone" dataKey="surstockPct" name="Taux de surstock (%)" stroke="#E99824" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          ) : null}

          <section data-animate="item" className="stokora-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--stokora-border)] px-5 py-3.5 text-xs">
              <span className="font-semibold text-[var(--stokora-navy)]">
                {formatInt(totalCount)} lignes mensuelles · affichage {offset + 1}–{Math.min(offset + PAGE_SIZE, totalCount)}
              </span>
              <span className="text-[var(--stokora-text-muted)]">
                Valorisation au coût d&apos;acquisition uniquement · Observations journalières
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[920px] text-left text-xs">
                <thead className="bg-[var(--stokora-surface)] text-[11px] uppercase tracking-wider text-[var(--stokora-text-muted)]">
                  <tr>
                    <th className="px-4 py-3">Mois</th>
                    <th className="px-4 py-3">Produit</th>
                    <th className="px-4 py-3">Site</th>
                    <th className="px-4 py-3">Catégorie</th>
                    <th className="px-4 py-3 text-right">Rupture</th>
                    <th className="px-4 py-3 text-right">Surstock</th>
                    <th className="px-4 py-3 text-right">Disponibilité</th>
                    <th className="px-4 py-3 text-right">Rotation</th>
                    <th className="px-4 py-3 text-right">Valeur stock (coût)</th>
                    <th className="px-4 py-3 text-right">Complétude</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {data.items.map((row) => (
                    <tr
                      key={`${row.period_month}-${row.site_id}-${row.product_id}`}
                      className="hover:bg-[var(--stokora-surface)]/60"
                    >
                      <td className="tabular-nums px-4 py-3 font-medium text-[var(--stokora-navy)]">{row.period_month}</td>
                      <td className="px-4 py-3 font-medium text-[var(--stokora-text)]">{row.product_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{row.site_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{row.category_id}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[var(--stokora-danger)]">
                        {formatRatePct(row.stockout_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[#B87009]">
                        {formatRatePct(row.overstock_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right text-[var(--stokora-success)]">
                        {formatRatePct(row.availability_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right text-[var(--stokora-text)]">
                        {formatTurnover(row.inventory_turnover, row.kpi_status)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-medium text-[var(--stokora-text)]">
                        {formatCurrency(row.avg_inventory_value_at_cost, row.currency)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right text-[var(--stokora-text-muted)]">
                        {formatRatePct(row.completeness_rate)}
                        {row.missing_days > 0 ? ` (${row.missing_days} j mq.)` : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-[var(--stokora-border)] px-5 py-3">
              <button
                type="button"
                disabled={!hasPrev}
                onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--stokora-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--stokora-text)] disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> Précédent
              </button>
              <span className="text-xs text-[var(--stokora-text-muted)]">
                Page {Math.floor(offset / PAGE_SIZE) + 1} / {Math.max(1, Math.ceil(totalCount / PAGE_SIZE))}
              </span>
              <button
                type="button"
                disabled={!hasNext}
                onClick={() => setOffset((o) => o + PAGE_SIZE)}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--stokora-border)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--stokora-text)] disabled:opacity-40"
              >
                Suivant <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </section>
        </MotionSection>
      ) : null}
    </div>
  );
}
