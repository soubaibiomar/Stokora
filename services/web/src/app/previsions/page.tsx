"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, TrendingUp } from "lucide-react";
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
import type {
  ForecastDailyItem,
  ForecastMetadataResponse,
  ForecastModelMetricItem,
  ForecastWeeklyItem,
} from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { KpiCard } from "@/components/KpiCard";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, SkeletonGrid, SkeletonPanel } from "@/components/StatusStates";

export default function PrevisionsP01Page() {
  const { session, selectedDataset } = useSession();
  const [meta, setMeta] = useState<ForecastMetadataResponse | null>(null);
  const [models, setModels] = useState<ForecastModelMetricItem[]>([]);
  const [siteId, setSiteId] = useState("");
  const [origin, setOrigin] = useState("");
  const [selectedProduct, setSelectedProduct] = useState("");
  const [weekly, setWeekly] = useState<ForecastWeeklyItem[]>([]);
  const [daily, setDaily] = useState<ForecastDailyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ status?: number; code?: string; message: string } | null>(null);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    Promise.all([
      apiClient.getForecastMetadata(selectedDataset || undefined, ctrl.signal),
      apiClient.getForecastModels(selectedDataset || undefined, ctrl.signal),
    ])
      .then(([m, mod]) => {
        setMeta(m);
        setModels(mod.items);
        setSiteId((prev) => prev || m.available_sites[0] || "");
        setOrigin((prev) => prev || m.latest_complete_origins[0] || "");
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          code: err instanceof ApiClientError ? err.code : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement des métadonnées de prévision.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  const loadWeekly = useCallback(() => {
    if (!session || !origin) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getForecastsWeekly(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          forecast_origin: origin,
          limit: 50,
        },
        ctrl.signal
      )
      .then((res) => {
        setWeekly(res.items);
        setSelectedProduct((prev) =>
          prev && res.items.some((i) => i.product_id === prev) ? prev : res.items[0]?.product_id || ""
        );
        setLoading(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          code: err instanceof ApiClientError ? err.code : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement des prévisions.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, origin]);

  useEffect(() => {
    return loadWeekly();
  }, [loadWeekly]);

  useEffect(() => {
    if (!session || !origin || !selectedProduct) {
      setDaily([]);
      return;
    }
    const ctrl = new AbortController();
    apiClient
      .getForecastsDaily(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          product_id: selectedProduct,
          forecast_origin: origin,
          limit: 14,
        },
        ctrl.signal
      )
      .then((dRes) => {
        setDaily(dRes.items.slice().sort((a, b) => a.horizon_day - b.horizon_day));
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, origin, selectedProduct]);

  const p01Model = models.find((m) => m.business_requirement === "P01");
  const activeWeekly = weekly.find((w) => w.product_id === selectedProduct) || weekly[0] || null;
  const total7dAll = weekly.reduce((acc, r) => acc + r.predicted_7d_quantity, 0);

  const chartData = daily.map((d) => ({
    jour: `J+${d.horizon_day} (${d.target_date.slice(5)})`,
    demande_predite: Number(d.predicted_quantity.toFixed(2)),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            Intelligence prédictive · P01
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Prévisions de la demande à 7 jours
          </h1>
          <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
            Quelle sera la demande de chaque produit au cours des sept prochains jours afin d&apos;anticiper les risques de rupture et de surstock ?
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Site</span>
            <select
              aria-label="Filtrer par site"
              value={siteId}
              onChange={(e) => setSiteId(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              {(meta?.available_sites ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Origine (date métier simulée)</span>
            <select
              aria-label="Sélectionner la date origine simulée"
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              {(meta?.latest_complete_origins ?? []).slice(0, 15).map((o) => (
                <option key={o} value={o}>{o}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Produit (courbe J+1..J+7)</span>
            <select
              aria-label="Sélectionner un produit"
              value={selectedProduct}
              onChange={(e) => setSelectedProduct(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              {weekly.map((w) => (
                <option key={w.product_id} value={w.product_id}>
                  {w.product_id} ({w.category_id})
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {/* Explicit simulated business date & target semantics banner */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--stokora-border)] bg-white px-4 py-3 text-xs text-[var(--stokora-text-muted)]">
        <span className="inline-flex items-center gap-2">
          <Info className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
          <span>
            <strong>Date métier simulée :</strong> {origin || "—"} (jeu synthétique 2023–2025, non assimilable à décembre 2026) ·{" "}
            <strong>Cible :</strong> ventes observables satisfaites (<code>observed_fulfilled_sales</code>) ·{" "}
            <strong>Snapshot :</strong> <code>{meta?.snapshot_id?.slice(0, 12) || "—"}</code>
          </span>
        </span>
        <span className="rounded-full bg-[var(--stokora-surface-subtle)] px-2.5 py-0.5 font-medium text-[var(--stokora-navy)]">
          Modèle : {p01Model?.model_name || "mllib_gbt_regressor"}
        </span>
      </div>

      {error ? (
        <ErrorBanner
          status={error.status}
          message={
            error.code === "incomplete_forecast_horizon"
              ? `Horizon incomplet détecté : ${error.message}`
              : error.message
          }
          onRetry={() => loadWeekly()}
        />
      ) : null}

      {loading ? (
        <>
          <SkeletonGrid count={4} />
          <SkeletonPanel />
        </>
      ) : weekly.length === 0 ? (
        <EmptyState
          title="Aucune prévision complète disponible"
          description="Aucun horizon complet de 7 jours n'est disponible pour les filtres sélectionnés. Les horizons incomplets ne sont jamais sommés."
        />
      ) : (
        <>
          <MotionSection className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard
              label="Demande 7j (site sélectionné)"
              value={`${Math.round(total7dAll).toLocaleString("fr-FR")} u`}
              sublabel={`${weekly.length} produits à horizon complet (7/7 jours)`}
              tone="brand"
            />
            <KpiCard
              label="Produit suivi (7 jours)"
              value={activeWeekly ? `${activeWeekly.predicted_7d_quantity.toFixed(1)} u` : "—"}
              sublabel={activeWeekly ? `${activeWeekly.product_id} · Complétude : 7/7 (${activeWeekly.eligibility_status})` : ""}
              tone="brand"
            />
            <KpiCard
              label="MAE / WAPE test 2025 (synthétique)"
              value={p01Model?.mae != null && p01Model?.wape != null ? `${p01Model.mae.toFixed(4)} / ${(p01Model.wape * 100).toFixed(2)} %` : "3,0578 / 23,17 %"}
              sublabel="Gain -16,47 % MAE vs meilleure référence (3,6606) · WAPE ≠ précision %"
              tone="success"
            />
            <KpiCard
              label="Limite censure rupture (test 2025)"
              value="10,5988 MAE"
              sublabel="Contre 2,9181 sans rupture (WAPE censurée : 119,73 %)"
              tone="warning"
            />
          </MotionSection>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            {/* Daily 7-day forecast line chart (NO invented confidence bands!) */}
            <MotionSection className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5 lg:col-span-2">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[var(--stokora-navy)]">
                    Trajectoire journalière J+1 à J+7 — {selectedProduct}
                  </h2>
                  <p className="text-xs text-[var(--stokora-text-muted)]">
                    Prévisions ponctuelles issues de <code>{p01Model?.model_name || "mllib_gbt_regressor"}</code> · Aucun intervalle de confiance non calibré affiché.
                  </p>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Horizon complet 7/7
                </span>
              </div>
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="jour" tick={{ fontSize: 11, fill: "#475569" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
                    <Tooltip />
                    <Legend />
                    <Line
                      type="monotone"
                      dataKey="demande_predite"
                      name="Demande prédite (ventes observables)"
                      stroke="#4F46E5"
                      strokeWidth={2.5}
                      dot={{ r: 4, fill: "#0B153B" }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </MotionSection>

            {/* Model evaluation & stockout censoring transparency card */}
            <MotionSection className="space-y-4 rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
                <h2 className="text-base font-semibold text-[var(--stokora-navy)]">
                  Évaluation historique (verrouillée 2025)
                </h2>
              </div>
              <dl className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                  <dt className="text-[var(--stokora-text-muted)]">MAE</dt>
                  <dd className="mt-1 font-semibold text-[var(--stokora-navy)]">{p01Model?.mae?.toFixed(4) ?? "3.0578"}</dd>
                </div>
                <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                  <dt className="text-[var(--stokora-text-muted)]">RMSE</dt>
                  <dd className="mt-1 font-semibold text-[var(--stokora-navy)]">{p01Model?.rmse?.toFixed(4) ?? "4.3756"}</dd>
                </div>
                <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                  <dt className="text-[var(--stokora-text-muted)]">WAPE</dt>
                  <dd className="mt-1 font-semibold text-[var(--stokora-navy)]">
                    {p01Model?.wape != null ? `${(p01Model.wape * 100).toFixed(2)} %` : "23.17 %"}
                  </dd>
                </div>
                <div className="rounded-xl bg-[var(--stokora-surface)] p-3">
                  <dt className="text-[var(--stokora-text-muted)]">MASE</dt>
                  <dd className="mt-1 font-semibold text-[var(--stokora-navy)]">{p01Model?.mase?.toFixed(4) ?? "0.6306"}</dd>
                </div>
              </dl>
              <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900">
                <p className="flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  Avertissement censure par rupture de stock
                </p>
                <p className="mt-1 leading-relaxed">
                  Le modèle prédit les ventes observables sous hypothèses synthétiques, et non la demande client non contrainte.
                  Sur les jours en rupture, l&apos;erreur atteint <strong>10,5988 MAE (119,73 % WAPE)</strong> contre{" "}
                  <strong>2,9181 MAE</strong> hors rupture.
                </p>
              </div>
            </MotionSection>
          </div>

          {/* Complete 7-day forecast comparison table */}
          <MotionSection className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
            <h2 className="mb-3 text-base font-semibold text-[var(--stokora-navy)]">
              Synthèse 7 jours par produit ({weekly.length} horizons complets)
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--stokora-border)] text-[var(--stokora-text-muted)]">
                    <th className="py-2.5 pr-3 font-medium">Produit</th>
                    <th className="py-2.5 pr-3 font-medium">Catégorie</th>
                    <th className="py-2.5 pr-3 font-medium">Site</th>
                    <th className="py-2.5 pr-3 font-medium">Origine</th>
                    <th className="py-2.5 pr-3 font-medium text-right">Demande 7j (u)</th>
                    <th className="py-2.5 pr-3 font-medium">Complétude</th>
                    <th className="py-2.5 font-medium">Éligibilité</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {weekly.map((row) => (
                    <tr
                      key={`${row.site_id}-${row.product_id}`}
                      onClick={() => setSelectedProduct(row.product_id)}
                      className={`cursor-pointer transition-colors hover:bg-[var(--stokora-surface-subtle)] ${
                        row.product_id === selectedProduct ? "bg-[var(--stokora-surface-subtle)]/70" : ""
                      }`}
                    >
                      <td className="py-2.5 pr-3 font-semibold text-[var(--stokora-navy)]">{row.product_id}</td>
                      <td className="py-2.5 pr-3 text-[var(--stokora-text-muted)]">{row.category_id}</td>
                      <td className="py-2.5 pr-3">{row.site_id}</td>
                      <td className="py-2.5 pr-3 font-mono text-[11px]">{row.forecast_origin}</td>
                      <td className="py-2.5 pr-3 text-right font-semibold">{row.predicted_7d_quantity.toFixed(2)}</td>
                      <td className="py-2.5 pr-3">
                        <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                          {row.horizon_days_present}/7 ({row.horizon_completeness})
                        </span>
                      </td>
                      <td className="py-2.5">
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                          {row.eligibility_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </MotionSection>
        </>
      )}
    </div>
  );
}
