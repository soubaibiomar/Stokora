"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Info, Sparkles } from "lucide-react";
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
import type { ForecastMetadataResponse, ForecastSeasonalItem } from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { KpiCard } from "@/components/KpiCard";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, SkeletonGrid, SkeletonPanel } from "@/components/StatusStates";

const SEASON_FR: Record<string, string> = {
  winter: "Hiver",
  spring: "Printemps",
  summer: "Été",
  autumn: "Automne",
};

export default function PrevisionsSaisonnieresP02Page() {
  const { session, selectedDataset } = useSession();
  const [meta, setMeta] = useState<ForecastMetadataResponse | null>(null);
  const [siteId, setSiteId] = useState("");
  const [season, setSeason] = useState("");
  const [onlyDisagree, setOnlyDisagree] = useState(false);
  const [items, setItems] = useState<ForecastSeasonalItem[]>([]);
  const [limitation, setLimitation] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    apiClient
      .getForecastMetadata(selectedDataset || undefined, ctrl.signal)
      .then((m) => setMeta(m))
      .catch(() => {});
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  const loadSeasonal = useCallback(() => {
    if (!session) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    apiClient
      .getForecastsSeasonal(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          target_season: season || undefined,
          limit: 100,
        },
        ctrl.signal
      )
      .then((res) => {
        setItems(res.items);
        setLimitation(res.annual_cycles_limitation);
        setLoading(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement des prévisions saisonnières.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, season]);

  useEffect(() => {
    return loadSeasonal();
  }, [loadSeasonal]);

  const visible = onlyDisagree ? items.filter((r) => r.models_agree === false) : items;
  const regPos = items.filter((r) => r.regression_derived_increase_flag).length;
  const clsPos = items.filter((r) => r.classification_increase_flag).length;
  const disagreeCount = items.filter((r) => r.models_agree === false).length;

  const chartData = visible.slice(0, 10).map((r) => ({
    label: `${r.product_id} (${SEASON_FR[r.target_season] || r.target_season})`,
    reference: Number((r.reference_demand_daily ?? 0).toFixed(2)),
    predite: Number((r.predicted_seasonal_demand_daily ?? 0).toFixed(2)),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            Intelligence prédictive · P02
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Prévisions saisonnières (double modèle)
          </h1>
          <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
            Quels produits connaîtront une augmentation significative de la demande pendant les périodes saisonnières ?
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2.5">
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Site</span>
            <select
              aria-label="Filtrer par site"
              value={siteId}
              onChange={(e) => setSiteId(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              <option value="">Tous les sites autorisés</option>
              {(meta?.available_sites ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
            <span className="mb-1 font-medium">Saison</span>
            <select
              aria-label="Filtrer par saison"
              value={season}
              onChange={(e) => setSeason(e.target.value)}
              className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
            >
              <option value="">Toutes les saisons</option>
              {Object.entries(SEASON_FR).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]">
            <input
              type="checkbox"
              checked={onlyDisagree}
              onChange={(e) => setOnlyDisagree(e.target.checked)}
              className="rounded border-slate-300"
            />
            Désaccords uniquement ({disagreeCount})
          </label>
        </div>
      </div>

      {/* Explicit dual-model & experimental threshold disclaimer */}
      <div className="rounded-2xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs text-amber-900">
        <p className="flex items-center gap-2 font-semibold">
          <Info className="h-4 w-4 shrink-0" aria-hidden="true" />
          Seuil expérimental (+20 %) & séparation stricte des deux modèles
        </p>
        <p className="mt-1 leading-relaxed">
          {limitation || "Entraîné sur 3 cycles annuels synthétiques (2023–2025) — non suffisant pour des prévisions commerciales annuelles robustes."} ·{" "}
          Régression continue : <code>p02_rf_regressor</code> (MAE 1,3356) · Classification directe :{" "}
          <code>p02_logistic_classifier</code> (F1 0,8312, <strong>probabilités non calibrées</strong>).
        </p>
      </div>

      {error ? <ErrorBanner status={error.status} message={error.message} onRetry={() => loadSeasonal()} /> : null}

      {loading ? (
        <>
          <SkeletonGrid count={4} />
          <SkeletonPanel />
        </>
      ) : visible.length === 0 ? (
        <EmptyState
          title="Aucune prévision saisonnière correspondante"
          description="Ajustez vos filtres de site, saison ou désaccord pour afficher les prédictions."
        />
      ) : (
        <>
          <MotionSection className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard label="Séries évaluées" value={String(items.length)} sublabel="Année test verrouillée 2025 · Synthétique" tone="brand" />
            <KpiCard label="Hausses ≥ +20 % (Régresseur RF)" value={String(regPos)} sublabel="p02_rf_regressor (seuil expérimental)" tone="brand" />
            <KpiCard label="Hausses (Classifieur Logistique)" value={String(clsPos)} sublabel="p02_logistic_classifier (non calibré)" tone="success" />
            <KpiCard label="Désaccords entre modèles" value={String(disagreeCount)} sublabel="Affichés explicitement ci-dessous" tone="warning" />
          </MotionSection>

          <MotionSection className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
            <div className="mb-3 flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-[var(--stokora-navy)]">
                Demande de référence vs demande saisonnière prédite (Top 10)
              </h2>
            </div>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 24 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#475569" }} angle={-15} textAnchor="end" interval={0} />
                  <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="reference" name="Référence (u/j)" fill="#94A3B8" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="predite" name="Prédite RF (u/j)" fill="#4F46E5" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </MotionSection>

          <MotionSection className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
            <h2 className="mb-3 text-base font-semibold text-[var(--stokora-navy)]">
              Classement saisonnier détaillé ({visible.length} lignes)
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--stokora-border)] text-[var(--stokora-text-muted)]">
                    <th className="py-2.5 pr-3 font-medium">Produit</th>
                    <th className="py-2.5 pr-3 font-medium">Site</th>
                    <th className="py-2.5 pr-3 font-medium">Saison</th>
                    <th className="py-2.5 pr-3 font-medium text-right">Réf. (u/j)</th>
                    <th className="py-2.5 pr-3 font-medium text-right">Prédite RF</th>
                    <th className="py-2.5 pr-3 font-medium text-right">Hausse RF</th>
                    <th className="py-2.5 pr-3 font-medium">Drapeau RF (≥20 %)</th>
                    <th className="py-2.5 pr-3 font-medium">Classif. Logistique</th>
                    <th className="py-2.5 font-medium">Accord</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {visible.slice(0, 40).map((r) => (
                    <tr key={`${r.site_id}-${r.product_id}-${r.target_year}-${r.target_season}`}>
                      <td className="py-2.5 pr-3 font-semibold text-[var(--stokora-navy)]">
                        {r.product_id} <span className="font-normal text-[var(--stokora-text-muted)]">({r.category_id})</span>
                      </td>
                      <td className="py-2.5 pr-3">{r.site_id}</td>
                      <td className="py-2.5 pr-3">{SEASON_FR[r.target_season] || r.target_season} {r.target_year}</td>
                      <td className="py-2.5 pr-3 text-right">{r.reference_demand_daily?.toFixed(2) ?? "—"}</td>
                      <td className="py-2.5 pr-3 text-right font-semibold">{r.predicted_seasonal_demand_daily?.toFixed(2) ?? "—"}</td>
                      <td className="py-2.5 pr-3 text-right font-semibold">
                        {r.predicted_seasonal_uplift_pct != null ? `${(r.predicted_seasonal_uplift_pct * 100).toFixed(1)} %` : "—"}
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${r.regression_derived_increase_flag ? "bg-indigo-50 text-indigo-700" : "bg-slate-100 text-slate-600"}`}>
                          {r.regression_derived_increase_flag ? "Hausse ≥ 20 %" : "Stable"}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${r.classification_increase_flag ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}>
                          {r.classification_increase_flag ? "Hausse" : "Stable"}
                          {r.classification_raw_score != null ? ` (${r.classification_raw_score.toFixed(2)} brut)` : ""}
                        </span>
                      </td>
                      <td className="py-2.5">
                        {r.models_agree === false ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                            <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                            Désaccord
                          </span>
                        ) : (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] text-emerald-700">Accord</span>
                        )}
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
