"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiClient, ApiClientError } from "@/lib/api-client";
import {
  formatCurrency,
  formatDecimal,
  formatInt,
  formatSeasonFr,
  formatSignedUpliftRatio,
} from "@/lib/format";
import type {
  FilterMetadataResponse,
  ProductRankingsResponse,
  SeasonalSalesResponse,
} from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, ProvenanceBar, SkeletonPanel } from "@/components/StatusStates";

const PAGE_SIZE = 20;

export default function AnalyseVentesPage() {
  const { session, selectedDataset } = useSession();
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [seasonLabel, setSeasonLabel] = useState("");
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState<FilterMetadataResponse | null>(null);
  const [sales, setSales] = useState<SeasonalSalesResponse | null>(null);
  const [rankings, setRankings] = useState<ProductRankingsResponse | null>(null);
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
    Promise.all([
      apiClient.getSeasonality(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          category_id: categoryId || undefined,
          season_label: seasonLabel || undefined,
          limit: PAGE_SIZE,
          offset,
        },
        ctrl.signal
      ),
      apiClient.getProductRankings(
        {
          dataset: selectedDataset || undefined,
          category_id: categoryId || undefined,
          season_label: seasonLabel || undefined,
          limit: 10,
          offset: 0,
        },
        ctrl.signal
      ),
    ])
      .then(([sRes, rRes]) => {
        setSales(sRes);
        setRankings(rRes);
        setLoading(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement des ventes saisonnières.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, categoryId, seasonLabel, offset]);

  useEffect(() => {
    return loadData();
  }, [loadData, reloadTick]);

  const seasonChart = useMemo(() => {
    const map = new Map<string, { units: number; rev: number }>();
    for (const r of sales?.items ?? []) {
      const k = `${r.year} · ${formatSeasonFr(r.season_label)}`;
      const cur = map.get(k) ?? { units: 0, rev: 0 };
      cur.units += r.units_sold_total;
      cur.rev += Number(r.revenue_total);
      map.set(k, cur);
    }
    return Array.from(map.entries()).map(([periode, v]) => ({
      periode,
      unites: v.units,
      chiffreAffaires: Number(v.rev.toFixed(2)),
    }));
  }, [sales]);

  const totalCount = sales?.pagination.total_count ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            A02 · Tendances & classements saisonniers
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Analyse des ventes
          </h1>
          <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
            Volumes vendus, chiffre d&apos;affaires, indice saisonnier et classements produits par saison.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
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

          <select
            aria-label="Filtrer par saison"
            value={seasonLabel}
            onChange={(e) => {
              setSeasonLabel(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
          >
            <option value="">Toutes les saisons</option>
            {(filters?.seasons ?? ["winter", "spring", "summer", "autumn"]).map((s) => (
              <option key={s} value={s}>{formatSeasonFr(s)}</option>
            ))}
          </select>
        </div>
      </div>

      <ProvenanceBar provenance={sales} />

      {error ? (
        <ErrorBanner status={error.status} message={error.message} onRetry={() => setReloadTick((t) => t + 1)} />
      ) : null}

      {loading && !sales ? (
        <SkeletonPanel heightClass="h-80" />
      ) : sales && sales.items.length === 0 ? (
        <EmptyState title="Aucune vente saisonnière" description="Aucun enregistrement pour les filtres sélectionnés." />
      ) : sales ? (
        <MotionSection triggerKey={`${sales.snapshot_id}-${offset}-${siteId}-${categoryId}-${seasonLabel}`} className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section data-animate="item" className="stokora-card p-5">
              <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
                Unités vendues par période saisonnière (page courante)
              </h2>
              <div className="mt-4 h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={seasonChart} margin={{ top: 8, right: 16, left: 0, bottom: 16 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E7F2" vertical={false} />
                    <XAxis dataKey="periode" tick={{ fontSize: 10, fill: "#525E7A" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#525E7A" }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="unites" name="Unités vendues" fill="#267CF6" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section data-animate="item" className="stokora-card overflow-hidden">
              <div className="border-b border-[var(--stokora-border)] px-5 py-3.5">
                <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
                  Classement produits par demande saisonnière (Top 10)
                </h2>
                <p className="text-xs text-[var(--stokora-text-muted)]">
                  Calendrier simulé · trié par moyenne journalière
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[460px] text-left text-xs">
                  <thead className="bg-[var(--stokora-surface)] text-[11px] uppercase tracking-wider text-[var(--stokora-text-muted)]">
                    <tr>
                      <th className="px-4 py-2.5">Rang</th>
                      <th className="px-3 py-2.5">Produit</th>
                      <th className="px-3 py-2.5">Saison</th>
                      <th className="px-3 py-2.5 text-right">Moy./j</th>
                      <th className="px-3 py-2.5 text-right">Indice</th>
                      <th className="px-4 py-2.5 text-right">CA total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--stokora-border)]">
                    {(rankings?.items ?? []).map((rk) => (
                      <tr key={`${rk.season_label}-${rk.product_id}`} className="hover:bg-[var(--stokora-surface)]/60">
                        <td className="px-4 py-2.5 font-semibold text-[var(--stokora-navy)]">#{rk.seasonal_rank}</td>
                        <td className="px-3 py-2.5 font-medium text-[var(--stokora-text)]">{rk.product_id}</td>
                        <td className="px-3 py-2.5 text-[var(--stokora-text-muted)]">{formatSeasonFr(rk.season_label)}</td>
                        <td className="tabular-nums px-3 py-2.5 text-right">{formatDecimal(rk.avg_daily_units)}</td>
                        <td className="tabular-nums px-3 py-2.5 text-right font-semibold text-[var(--stokora-violet)]">
                          {rk.seasonal_demand_index !== null ? `${formatDecimal(rk.seasonal_demand_index)}×` : "Indisponible"}
                        </td>
                        <td className="tabular-nums px-4 py-2.5 text-right font-medium">
                          {formatCurrency(rk.revenue_total, rk.currency)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <section data-animate="item" className="stokora-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--stokora-border)] px-5 py-3.5 text-xs">
              <span className="font-semibold text-[var(--stokora-navy)]">
                Détail saisonnier ({formatInt(totalCount)} lignes)
              </span>
              <span className="text-[var(--stokora-text-muted)]">
                Croissance YoY affichée en % à partir du ratio fractionnel API
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[840px] text-left text-xs">
                <thead className="bg-[var(--stokora-surface)] text-[11px] uppercase tracking-wider text-[var(--stokora-text-muted)]">
                  <tr>
                    <th className="px-4 py-3">Année</th>
                    <th className="px-4 py-3">Saison</th>
                    <th className="px-4 py-3">Produit</th>
                    <th className="px-4 py-3">Site</th>
                    <th className="px-4 py-3 text-right">Jours obs.</th>
                    <th className="px-4 py-3 text-right">Unités</th>
                    <th className="px-4 py-3 text-right">CA total</th>
                    <th className="px-4 py-3 text-right">Indice saison.</th>
                    <th className="px-4 py-3 text-right">Évolution YoY</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {sales.items.map((r) => (
                    <tr
                      key={`${r.year}-${r.season_label}-${r.site_id}-${r.product_id}`}
                      className="hover:bg-[var(--stokora-surface)]/60"
                    >
                      <td className="tabular-nums px-4 py-3 font-medium text-[var(--stokora-navy)]">{r.year}</td>
                      <td className="px-4 py-3">{formatSeasonFr(r.season_label)}</td>
                      <td className="px-4 py-3 font-medium text-[var(--stokora-text)]">{r.product_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{r.site_id}</td>
                      <td className="tabular-nums px-4 py-3 text-right">{r.observed_days}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-medium">{formatInt(r.units_sold_total)}</td>
                      <td className="tabular-nums px-4 py-3 text-right">{formatCurrency(r.revenue_total, r.currency)}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[var(--stokora-violet)]">
                        {r.seasonal_demand_index !== null ? `${formatDecimal(r.seasonal_demand_index)}×` : "Indisponible"}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right">
                        {formatSignedUpliftRatio(r.yoy_growth_pct)}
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
