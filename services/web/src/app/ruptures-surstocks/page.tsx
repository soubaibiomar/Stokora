"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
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
import { formatCurrency, formatInt, formatRatePct } from "@/lib/format";
import type { FilterMetadataResponse, StockRiskResponse } from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, ProvenanceBar, SkeletonPanel } from "@/components/StatusStates";

const PAGE_SIZE = 15;

export default function RupturesSurstocksPage() {
  const { session, selectedDataset } = useSession();
  const [mode, setMode] = useState<"stockouts" | "overstock">("stockouts");
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState<FilterMetadataResponse | null>(null);
  const [data, setData] = useState<StockRiskResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    apiClient.getFilters(selectedDataset || undefined, ctrl.signal).then(setFilters).catch(() => {});
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  const loadData = useCallback(() => {
    if (!session) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    const fn = mode === "stockouts" ? apiClient.getStockouts : apiClient.getOverstock;
    fn(
      {
        dataset: selectedDataset || undefined,
        site_id: siteId || undefined,
        category_id: categoryId || undefined,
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
          message: err instanceof Error ? err.message : "Erreur de chargement du classement.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, mode, siteId, categoryId, offset]);

  useEffect(() => {
    return loadData();
  }, [loadData, reloadTick]);

  const chartData = (data?.items ?? []).slice(0, 10).map((r) => ({
    label: `${r.product_id} (${r.site_id})`,
    valeur: Number(((mode === "stockouts" ? r.stockout_rate : r.overstock_rate) * 100).toFixed(2)),
  }));

  const totalCount = data?.pagination.total_count ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-danger)]">
            A01 · Analyse des risques stock
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Ruptures et surstocks
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--stokora-text-muted)]">
            Quels sont les produits les plus touchés par les ruptures de stock et les surstocks, en fonction des sites et des périodes ?
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div role="tablist" aria-label="Dimension de classement" className="inline-flex rounded-xl border border-[var(--stokora-border)] bg-white p-1">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "stockouts"}
              onClick={() => {
                setMode("stockouts");
                setOffset(0);
              }}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                mode === "stockouts" ? "bg-[var(--stokora-danger)] text-white" : "text-[var(--stokora-text-muted)] hover:text-[var(--stokora-text)]"
              }`}
            >
              Ruptures de stock
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "overstock"}
              onClick={() => {
                setMode("overstock");
                setOffset(0);
              }}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                mode === "overstock" ? "bg-[var(--stokora-warning)] text-white" : "text-[var(--stokora-text-muted)] hover:text-[var(--stokora-text)]"
              }`}
            >
              Surstocks immobilisés
            </button>
          </div>

          <select
            aria-label="Filtrer par site"
            value={siteId}
            onChange={(e) => {
              setSiteId(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
          >
            <option value="">Tous les sites</option>
            {(filters?.sites ?? []).map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>

          <select
            aria-label="Filtrer par catégorie"
            value={categoryId}
            onChange={(e) => {
              setCategoryId(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
          >
            <option value="">Toutes les catégories</option>
            {(filters?.categories ?? []).map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
      </div>

      <ProvenanceBar provenance={data} />

      {error ? (
        <ErrorBanner status={error.status} message={error.message} onRetry={() => setReloadTick((t) => t + 1)} />
      ) : null}

      {loading && !data ? (
        <SkeletonPanel heightClass="h-80" />
      ) : data && data.items.length === 0 ? (
        <EmptyState title="Aucun produit classé" description="Aucun résultat pour ces filtres." />
      ) : data ? (
        <MotionSection triggerKey={`${mode}-${data.snapshot_id}-${offset}-${siteId}-${categoryId}`} className="space-y-6">
          <section data-animate="item" className="stokora-card p-5">
            <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
              {mode === "stockouts"
                ? "Top 10 produits-sites par taux de rupture observé (%)"
                : "Top 10 produits-sites par taux de surstock observé (%)"}
            </h2>
            <p className="mt-0.5 text-xs text-[var(--stokora-text-muted)]">
              Mesure sur observations journalières (aucune durée intra-journalière inférée).
            </p>
            <div className="mt-4 h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} layout="vertical" margin={{ top: 4, right: 24, left: 10, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E7F2" horizontal={false} />
                  <XAxis type="number" unit="%" tick={{ fontSize: 11, fill: "#525E7A" }} />
                  <YAxis type="category" dataKey="label" width={140} tick={{ fontSize: 11, fill: "#121A36" }} />
                  <Tooltip formatter={(v) => [`${v} %`, mode === "stockouts" ? "Taux de rupture" : "Taux de surstock"]} />
                  <Bar
                    dataKey="valeur"
                    fill={mode === "stockouts" ? "#D93848" : "#E99824"}
                    radius={[0, 6, 6, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section data-animate="item" className="stokora-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--stokora-border)] px-5 py-3.5 text-xs">
              <span className="font-semibold text-[var(--stokora-navy)]">
                {formatInt(totalCount)} couples produit × site · page {Math.floor(offset / PAGE_SIZE) + 1}
              </span>
              <span className="text-[var(--stokora-text-muted)]">
                Valeur immobilisée calculée au coût d&apos;acquisition
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-xs">
                <thead className="bg-[var(--stokora-surface)] text-[11px] uppercase tracking-wider text-[var(--stokora-text-muted)]">
                  <tr>
                    <th className="px-4 py-3">Rang</th>
                    <th className="px-4 py-3">Produit</th>
                    <th className="px-4 py-3">Site</th>
                    <th className="px-4 py-3">Catégorie</th>
                    <th className="px-4 py-3 text-right">Jours rupture</th>
                    <th className="px-4 py-3 text-right">Taux rupture</th>
                    <th className="px-4 py-3 text-right">Taux surstock</th>
                    <th className="px-4 py-3 text-right">Disponibilité</th>
                    <th className="px-4 py-3 text-right">Immobilisé (coût)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {data.items.map((r) => (
                    <tr key={`${r.site_id}-${r.product_id}`} className="hover:bg-[var(--stokora-surface)]/60">
                      <td className="px-4 py-3 font-semibold text-[var(--stokora-navy)]">
                        #{mode === "stockouts" ? r.stockout_rank : r.overstock_rank}
                      </td>
                      <td className="px-4 py-3 font-medium text-[var(--stokora-text)]">{r.product_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{r.site_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{r.category_id}</td>
                      <td className="tabular-nums px-4 py-3 text-right">{r.stockout_days} / {r.total_days}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[var(--stokora-danger)]">
                        {formatRatePct(r.stockout_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[#B87009]">
                        {formatRatePct(r.overstock_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right text-[var(--stokora-success)]">
                        {formatRatePct(r.availability_rate)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-medium text-[var(--stokora-text)]">
                        {formatCurrency(r.immobilized_value_overstock, r.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-[var(--stokora-border)] px-5 py-3">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--stokora-border)] bg-white px-3 py-1.5 text-xs font-medium disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> Précédent
              </button>
              <span className="text-xs text-[var(--stokora-text-muted)]">
                {offset + 1}–{Math.min(offset + PAGE_SIZE, totalCount)} sur {formatInt(totalCount)}
              </span>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= totalCount}
                onClick={() => setOffset((o) => o + PAGE_SIZE)}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--stokora-border)] bg-white px-3 py-1.5 text-xs font-medium disabled:opacity-40"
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
