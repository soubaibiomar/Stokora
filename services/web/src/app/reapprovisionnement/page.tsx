"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, CheckCircle2, Play, ShieldAlert, ShoppingCart } from "lucide-react";
import { apiClient, ApiClientError } from "@/lib/api-client";
import type {
  ForecastMetadataResponse,
  ForecastWeeklyItem,
  OperationalProductInput,
  OptimizeDecisionResponse,
} from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { KpiCard } from "@/components/KpiCard";
import { MotionSection } from "@/components/MotionSection";
import { ErrorBanner, SkeletonPanel } from "@/components/StatusStates";

const MONEY_RE = /^\d+(\.\d{1,2})?$/;

const STATUS_LABELS: Record<string, string> = {
  OPTIMAL: "Optimal (HiGHS)",
  FEASIBLE: "Réalisable (écart non nul)",
  INFEASIBLE: "Infaisable",
  TIME_LIMIT: "Limite de temps atteinte",
  INVALID_INPUT: "Entrée invalide",
  UNAVAILABLE: "Indisponible",
};

export default function ReapprovisionnementD01Page() {
  const { session, selectedDataset } = useSession();
  const [meta, setMeta] = useState<ForecastMetadataResponse | null>(null);
  const [siteId, setSiteId] = useState("");
  const [origin, setOrigin] = useState("");
  const [budgetCap, setBudgetCap] = useState("2500.00");
  const [allocKey, setAllocKey] = useState("budget-hebdo-s52");
  const [products, setProducts] = useState<OperationalProductInput[]>([]);
  const [loadingInit, setLoadingInit] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<{ status?: number; message: string } | null>(null);
  const [decision, setDecision] = useState<OptimizeDecisionResponse | null>(null);

  useEffect(() => {
    if (!session) return;
    const ctrl = new AbortController();
    apiClient
      .getForecastMetadata(selectedDataset || undefined, ctrl.signal)
      .then((m) => {
        setMeta(m);
        setSiteId((prev) => prev || m.available_sites[0] || "");
        setOrigin((prev) => prev || m.latest_complete_origins[0] || "");
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Impossible de charger les métadonnées de prévision.",
        });
        setLoadingInit(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  useEffect(() => {
    if (!session || !siteId || !origin) return;
    const ctrl = new AbortController();
    setLoadingInit(true);
    setError(null);
    apiClient
      .getForecastsWeekly(
        { dataset: selectedDataset || undefined, site_id: siteId, forecast_origin: origin, limit: 8 },
        ctrl.signal
      )
      .then((res) => {
        const mapped: OperationalProductInput[] = res.items.slice(0, 6).map((w: ForecastWeeklyItem, idx: number) => ({
          product_id: w.product_id,
          unit_acquisition_cost: idx < 2 ? "25.00" : idx < 4 ? "18.50" : "12.00",
          currency: "MAD",
          available_inventory: 5,
          expected_receipts: 0,
          safety_stock_units: 10,
          lead_time_days: idx === 5 ? 7 : 2,
          moq_units: 5,
          order_multiple: 5,
          product_priority_tier: idx < 2 ? "A" : idx < 4 ? "B" : "C",
          is_eligible: true,
        }));
        setProducts(mapped);
        setLoadingInit(false);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError({
          status: err instanceof ApiClientError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Erreur de chargement des produits éligibles.",
        });
        setLoadingInit(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, origin]);

  const updateProduct = (idx: number, patch: Partial<OperationalProductInput>) => {
    setProducts((prev) => prev.map((p, i) => (i === idx ? { ...p, ...patch } : p)));
  };

  const handleRunOptimization = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!MONEY_RE.test(budgetCap.trim())) {
      setError({ message: "Le budget doit être un montant décimal exact (ex: 2500.00)." });
      return;
    }
    if (products.some((p) => !MONEY_RE.test(p.unit_acquisition_cost.trim()))) {
      setError({ message: "Chaque coût d'acquisition doit être un montant décimal exact (ex: 25.00)." });
      return;
    }
    setRunning(true);
    try {
      const scn = await apiClient.createDecisionScenario({
        site_id: siteId,
        dataset: selectedDataset || undefined,
        forecast_origin: origin,
        budget_cap: budgetCap.trim(),
        budget_allocation_key: allocKey.trim() || "budget-hebdo-s52",
        currency: "MAD",
        decision_timestamp: `${origin}T06:00:00+00:00`,
        max_forecast_age_days: 7,
        time_limit_s: 5.0,
        products,
      });
      const idemKey = `ui-opt-${scn.scenario_id}`;
      const opt = await apiClient.optimizeDecision(scn.scenario_id, { idempotencyKey: idemKey });
      setDecision(opt);
    } catch (err) {
      setError({
        status: err instanceof ApiClientError ? err.status : undefined,
        message: err instanceof Error ? err.message : "Échec de l'optimisation décisionnelle.",
      });
    } finally {
      setRunning(false);
    }
  };

  const res = decision?.result ?? null;
  const pctBudget =
    res && Number(res.total_budget) > 0
      ? Math.min(100, (Number(res.total_expenditure) / Number(res.total_budget)) * 100)
      : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            Optimisation décisionnelle · D01
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Réapprovisionnement sous contrainte budgétaire
          </h1>
          <p className="mt-1 text-sm text-[var(--stokora-text-muted)]">
            Quels produits doivent être réapprovisionnés en priorité avec un budget limité ?
          </p>
        </div>
        <Link
          href="/decisions"
          className="inline-flex items-center gap-2 rounded-xl border border-[var(--stokora-border)] bg-white px-4 py-2 text-xs font-semibold text-[var(--stokora-navy)] hover:bg-[var(--stokora-surface-subtle)]"
        >
          Voir validations &amp; historique
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>

      <div className="rounded-2xl border border-[var(--stokora-border)] bg-white px-4 py-3 text-xs text-[var(--stokora-text-muted)]">
        <span className="inline-flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-[var(--stokora-violet)]" aria-hidden="true" />
          <span>
            <strong>Validation humaine obligatoire :</strong> toute recommandation démarre au statut{" "}
            <code>pending_human_approval</code>. <strong>Aucune commande fournisseur automatique n&apos;est transmise.</strong>{" "}
            Calcul monétaire exact en centimes côté serveur (solveur HiGHS MILP temporel).
          </span>
        </span>
      </div>

      {error ? <ErrorBanner status={error.status} message={error.message} /> : null}

      {loadingInit ? (
        <SkeletonPanel />
      ) : (
        <MotionSection className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
          <form onSubmit={handleRunOptimization} className="space-y-5">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
                <span className="mb-1 font-medium">Site autorisé</span>
                <select
                  aria-label="Site du scénario"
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
                <span className="mb-1 font-medium">Origine des prévisions (simulée)</span>
                <select
                  aria-label="Origine des prévisions"
                  value={origin}
                  onChange={(e) => setOrigin(e.target.value)}
                  className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
                >
                  {(meta?.latest_complete_origins ?? []).slice(0, 10).map((o) => (
                    <option key={o} value={o}>{o}</option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
                <span className="mb-1 font-medium">Plafond budgétaire exact (MAD)</span>
                <input
                  type="text"
                  inputMode="decimal"
                  aria-label="Plafond budgétaire en MAD"
                  value={budgetCap}
                  onChange={(e) => setBudgetCap(e.target.value)}
                  className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-semibold text-[var(--stokora-navy)]"
                />
              </label>

              <label className="flex flex-col text-xs text-[var(--stokora-text-muted)]">
                <span className="mb-1 font-medium">Enveloppe budgétaire partagée</span>
                <input
                  type="text"
                  aria-label="Clé d'enveloppe budgétaire"
                  value={allocKey}
                  onChange={(e) => setAllocKey(e.target.value)}
                  className="rounded-xl border border-[var(--stokora-border)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
                />
              </label>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--stokora-border)] text-[var(--stokora-text-muted)]">
                    <th className="py-2 pr-2 font-medium">Produit</th>
                    <th className="py-2 pr-2 font-medium">Priorité</th>
                    <th className="py-2 pr-2 font-medium">Coût acq. (MAD)</th>
                    <th className="py-2 pr-2 font-medium">Stock dispo</th>
                    <th className="py-2 pr-2 font-medium">Stock sécu.</th>
                    <th className="py-2 pr-2 font-medium">Délai (j)</th>
                    <th className="py-2 pr-2 font-medium">MOQ</th>
                    <th className="py-2 font-medium">Multiple</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {products.map((p, idx) => (
                    <tr key={p.product_id}>
                      <td className="py-2 pr-2 font-semibold text-[var(--stokora-navy)]">{p.product_id}</td>
                      <td className="py-2 pr-2">
                        <select
                          aria-label={`Priorité ${p.product_id}`}
                          value={p.product_priority_tier}
                          onChange={(e) => updateProduct(idx, { product_priority_tier: e.target.value as "A" | "B" | "C" })}
                          className="rounded-lg border border-[var(--stokora-border)] bg-white px-2 py-1 text-xs"
                        >
                          <option value="A">A (Haute)</option>
                          <option value="B">B (Moyenne)</option>
                          <option value="C">C (Standard)</option>
                        </select>
                      </td>
                      <td className="py-2 pr-2">
                        <input
                          type="text"
                          aria-label={`Coût ${p.product_id}`}
                          value={p.unit_acquisition_cost}
                          onChange={(e) => updateProduct(idx, { unit_acquisition_cost: e.target.value })}
                          className="w-20 rounded-lg border border-[var(--stokora-border)] px-2 py-1 text-xs"
                        />
                      </td>
                      <td className="py-2 pr-2">
                        <input
                          type="number"
                          min={0}
                          aria-label={`Stock ${p.product_id}`}
                          value={p.available_inventory}
                          onChange={(e) => updateProduct(idx, { available_inventory: Math.max(0, Number(e.target.value) || 0) })}
                          className="w-16 rounded-lg border border-[var(--stokora-border)] px-2 py-1 text-xs"
                        />
                      </td>
                      <td className="py-2 pr-2">
                        <input
                          type="number"
                          min={0}
                          aria-label={`Stock sécurité ${p.product_id}`}
                          value={p.safety_stock_units}
                          onChange={(e) => updateProduct(idx, { safety_stock_units: Math.max(0, Number(e.target.value) || 0) })}
                          className="w-16 rounded-lg border border-[var(--stokora-border)] px-2 py-1 text-xs"
                        />
                      </td>
                      <td className="py-2 pr-2">
                        <input
                          type="number"
                          min={0}
                          max={30}
                          aria-label={`Délai ${p.product_id}`}
                          value={p.lead_time_days}
                          onChange={(e) => updateProduct(idx, { lead_time_days: Math.max(0, Number(e.target.value) || 0) })}
                          className="w-14 rounded-lg border border-[var(--stokora-border)] px-2 py-1 text-xs"
                        />
                      </td>
                      <td className="py-2 pr-2">
                        <input
                          type="number"
                          min={0}
                          aria-label={`MOQ ${p.product_id}`}
                          value={p.moq_units}
                          onChange={(e) => updateProduct(idx, { moq_units: Math.max(0, Number(e.target.value) || 0) })}
                          className="w-14 rounded-lg border border-[var(--stokora-border)] px-2 py-1 text-xs"
                        />
                      </td>
                      <td className="py-2">
                        <input
                          type="number"
                          min={1}
                          aria-label={`Multiple ${p.product_id}`}
                          value={p.order_multiple}
                          onChange={(e) => updateProduct(idx, { order_multiple: Math.max(1, Number(e.target.value) || 1) })}
                          className="w-14 rounded-lg border border-[var(--stokora-border)] px-2 py-1 text-xs"
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
              <p className="text-xs text-[var(--stokora-text-muted)]">
                Snapshot prévisionnel : <code>{meta?.snapshot_id?.slice(0, 12) || "—"}</code> · {products.length} produits sélectionnés
              </p>
              <button
                type="submit"
                disabled={running || products.length === 0}
                className="inline-flex items-center gap-2 rounded-xl bg-[var(--stokora-navy)] px-5 py-2.5 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#14235E] disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                {running ? "Optimisation HiGHS en cours..." : "Lancer l'optimisation D01"}
              </button>
            </div>
          </form>
        </MotionSection>
      )}

      {decision && res ? (
        <MotionSection className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard
              label="Statut solveur"
              value={STATUS_LABELS[res.status] || res.status}
              sublabel={`Écart relatif : ${res.optimality_gap != null ? `${(res.optimality_gap * 100).toFixed(4)} %` : "—"} · ${res.solve_time_ms.toFixed(1)} ms`}
              tone="success"
            />
            <KpiCard
              label="Dépense recommandée"
              value={`${res.total_expenditure} ${res.currency}`}
              sublabel={`Sur ${res.total_budget} ${res.currency} (reste : ${res.remaining_budget} ${res.currency})`}
              tone="brand"
            />
            <KpiCard
              label="Unités recommandées"
              value={`${res.total_recommended_units} u`}
              sublabel={`Besoin net : ${res.total_net_requirement_units} u · Non couvert : ${res.total_remaining_uncovered_units} u`}
              tone="brand"
            />
            <KpiCard
              label="Statut de validation"
              value="En attente"
              sublabel={`ID : ${decision.decision_id} · Validation humaine requise`}
              tone="warning"
            />
          </div>

          {/* Budget utilization bar */}
          <div className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="font-semibold text-[var(--stokora-navy)]">
                Consommation budgétaire ({pctBudget.toFixed(1)} %)
              </span>
              <span className="text-[var(--stokora-text-muted)]">
                {res.total_expenditure} / {res.total_budget} {res.currency}
              </span>
            </div>
            <div className="h-3 w-full overflow-hidden rounded-full bg-[var(--stokora-surface-subtle)]">
              <div
                className="h-full rounded-full bg-[var(--stokora-navy)] transition-all"
                style={{ width: `${pctBudget}%` }}
              />
            </div>

            <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-xs text-emerald-700">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                <span>
                  Décision persistée dans PostgreSQL (<code>{decision.decision_id}</code>) · Digest :{" "}
                  <code>{decision.recommendation_digest.slice(0, 12)}</code>
                </span>
              </div>
              <Link
                href={`/decisions?id=${encodeURIComponent(decision.decision_id)}`}
                className="inline-flex items-center gap-2 rounded-xl bg-[var(--stokora-violet)] px-4 py-2 text-xs font-semibold text-white hover:opacity-95"
              >
                <ShoppingCart className="h-3.5 w-3.5" aria-hidden="true" />
                Examiner et valider cette décision
              </Link>
            </div>
          </div>

          {/* Detailed recommendations table */}
          <div className="rounded-2xl border border-[var(--stokora-border)] bg-white p-5">
            <h2 className="mb-3 text-base font-semibold text-[var(--stokora-navy)]">
              Recommandations priorisées ({res.recommendations.length} produits)
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--stokora-border)] text-[var(--stokora-text-muted)]">
                    <th className="py-2 pr-3 font-medium">Rang</th>
                    <th className="py-2 pr-3 font-medium">Produit</th>
                    <th className="py-2 pr-3 font-medium">Priorité</th>
                    <th className="py-2 pr-3 font-medium text-right">Besoin net</th>
                    <th className="py-2 pr-3 font-medium text-right">Qté rec.</th>
                    <th className="py-2 pr-3 font-medium text-right">Non couvert</th>
                    <th className="py-2 pr-3 font-medium text-right">Coût ligne</th>
                    <th className="py-2 pr-3 font-medium">Arrivée / Pré-délai</th>
                    <th className="py-2 font-medium">Explications</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {res.recommendations.map((r) => (
                    <tr key={r.product_id}>
                      <td className="py-2.5 pr-3 font-semibold text-[var(--stokora-text-muted)]">#{r.priority_rank}</td>
                      <td className="py-2.5 pr-3 font-semibold text-[var(--stokora-navy)]">{r.product_id}</td>
                      <td className="py-2.5 pr-3">
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold">{r.priority_tier}</span>
                      </td>
                      <td className="py-2.5 pr-3 text-right">{r.net_requirement_units} u</td>
                      <td className="py-2.5 pr-3 text-right font-bold text-[var(--stokora-navy)]">{r.recommended_order_qty} u</td>
                      <td className="py-2.5 pr-3 text-right">{r.remaining_uncovered_units} u</td>
                      <td className="py-2.5 pr-3 text-right font-semibold">{r.estimated_line_cost} {r.currency}</td>
                      <td className="py-2.5 pr-3">
                        {r.earliest_arrival_day ? `J+${r.earliest_arrival_day}` : "Hors horizon"}
                        {r.pre_arrival_unpreventable_shortage > 0 ? (
                          <span className="ml-1 text-amber-700">(inévit.: {r.pre_arrival_unpreventable_shortage}u)</span>
                        ) : null}
                      </td>
                      <td className="py-2.5 text-[11px] text-[var(--stokora-text-muted)]">
                        {r.moq_overstock_units > 0 ? (
                          <span className="mr-1.5 inline-flex items-center gap-0.5 rounded bg-amber-100 px-1.5 py-0.5 text-amber-800">
                            <AlertTriangle className="h-3 w-3" /> +{r.moq_overstock_units}u MOQ
                          </span>
                        ) : null}
                        {r.constraint_explanations.join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </MotionSection>
      ) : null}
    </div>
  );
}
