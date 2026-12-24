"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, ArrowRight, Check, CheckCircle2, Loader2, Play, ShieldCheck } from "lucide-react";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import {
  Button,
  ErrorState,
  KeyValue,
  LoadingBlock,
  Metric,
  Notice,
  PageHeader,
  Panel,
  RatioBar,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { ApiClientError, apiClient } from "@/lib/api-client";
import { formatBusinessDate, formatCurrency, formatDecimal, formatInt, formatIsoDateTimeFr, shortHash } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { PRIORITY_LABELS, allSitesLabel, approvalStatus, eligibilityLabel, siteLabel, solverStatus } from "@/lib/labels";
import { grantedValues } from "@/lib/scope";
import { DUR, EASE, STAGGER, gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";
import type { ForecastWeeklyItem, OperationalProductInput, OptimizeDecisionResponse } from "@/lib/types";

const MONEY_RE = /^\d+(\.\d{1,2})?$/;
const STEPS = ["Périmètre", "Produits et contraintes", "Optimisation", "Recommandations", "Validation"] as const;

/**
 * Demonstration scenario defaults (unchanged from the qualified D01 screen). They are HYPOTHESES for a synthetic
 * tenant, not operational data, and are labelled as such in the UI.
 */
const DEFAULT_BUDGET = "2500.00";
const DEFAULT_ALLOCATION_KEY = "budget-hebdo-s52";
function defaultProducts(weekly: ForecastWeeklyItem[]): OperationalProductInput[] {
  return weekly.slice(0, 6).map((w, idx) => ({
    product_id: w.product_id,
    unit_acquisition_cost: idx < 2 ? "25.00" : idx < 4 ? "18.50" : "12.00",
    currency: "MAD",
    available_inventory: 5,
    expected_receipts: 0,
    reserved_units: 0,
    safety_stock_units: 10,
    lead_time_days: idx === 5 ? 7 : 2,
    moq_units: 5,
    order_multiple: 5,
    product_priority_tier: idx < 2 ? "A" : idx < 4 ? "B" : "C",
    is_eligible: true,
  }));
}

type RunPhase = "idle" | "scenario" | "solving";

export default function ReplenishmentPage() {
  const { session, selectedDataset } = useSession();
  const { forecastMeta } = useWorkspace();
  const ds = selectedDataset || undefined;
  const sites = useMemo(
    () => grantedValues(session?.sites, forecastMeta?.available_sites),
    [forecastMeta, session]
  );
  const origins = forecastMeta?.latest_complete_origins ?? [];

  const [step, setStep] = useState(0);
  const [siteId, setSiteId] = useState("");
  const [origin, setOrigin] = useState("");
  const [budget, setBudget] = useState(DEFAULT_BUDGET);
  const [allocKey, setAllocKey] = useState(DEFAULT_ALLOCATION_KEY);
  const [products, setProducts] = useState<OperationalProductInput[]>([]);
  const [phase, setPhase] = useState<RunPhase>("idle");
  const [runError, setRunError] = useState<{ status?: number; message: string } | null>(null);
  const [decision, setDecision] = useState<OptimizeDecisionResponse | null>(null);
  const [decisionInputs, setDecisionInputs] = useState<string | null>(null);
  const bodyRef = useRef<HTMLDivElement>(null);

  const site = siteId || sites[0] || "";
  const org = origin || origins[0] || "";

  // Same source as the qualified screen: weekly forecasts for the site/origin, first 6 products (limit 8).
  const weekly = useApi(
    (s) => apiClient.getForecastsWeekly({ dataset: ds, site_id: site, forecast_origin: org, limit: 8 }, s),
    [ds, site, org],
    !!session && !!site && !!org
  );
  useEffect(() => {
    if (weekly.data) setProducts(defaultProducts(weekly.data.items));
  }, [weekly.data]);
  const forecastByProduct = useMemo(() => new Map((weekly.data?.items ?? []).map((w) => [w.product_id, w])), [weekly.data]);

  const inputsKey = JSON.stringify({ site, org, budget: budget.trim(), allocKey: allocKey.trim(), products });
  const resultStale = !!decision && decisionInputs !== inputsKey;

  useGSAP(
    () => {
      if (!bodyRef.current || prefersReducedMotion()) return;
      gsap.fromTo(bodyRef.current, { opacity: 0, x: 14 }, { opacity: 1, x: 0, duration: DUR.route, ease: EASE.out, clearProps: "transform,opacity" });
    },
    { dependencies: [step] }
  );

  const budgetValid = MONEY_RE.test(budget.trim()) && Number(budget) > 0;
  const productErrors = products.map((p) => {
    const e: string[] = [];
    if (!MONEY_RE.test(p.unit_acquisition_cost.trim())) e.push("coût");
    for (const [k, v] of [
      ["stock disponible", p.available_inventory],
      ["réceptions", p.expected_receipts],
      ["réservations", p.reserved_units],
      ["stock de sécurité", p.safety_stock_units],
      ["délai", p.lead_time_days],
      ["MOQ", p.moq_units],
    ] as const) {
      if (!Number.isInteger(v) || v < 0) e.push(k);
    }
    if (!Number.isInteger(p.order_multiple) || p.order_multiple < 1) e.push("multiple");
    return e;
  });
  const productsValid = products.length > 0 && productErrors.every((e) => e.length === 0);
  const canGo = (target: number): boolean => {
    if (target <= 0) return true;
    if (target === 1) return budgetValid && !!site && !!org && allocKey.trim().length > 0;
    if (target === 2) return canGo(1) && productsValid;
    return !!decision;
  };

  const update = (idx: number, patch: Partial<OperationalProductInput>) => setProducts((prev) => prev.map((p, i) => (i === idx ? { ...p, ...patch } : p)));

  const run = async () => {
    if (phase !== "idle") return;
    if (decision && !resultStale) {
      setStep(3);
      return;
    }
    setRunError(null);
    setPhase("scenario");
    const snapshotKey = inputsKey;
    try {
      const scn = await apiClient.createDecisionScenario({
        site_id: site,
        dataset: ds,
        forecast_origin: org,
        budget_cap: budget.trim(),
        budget_allocation_key: allocKey.trim(),
        currency: "MAD",
        decision_timestamp: `${org}T06:00:00+00:00`,
        max_forecast_age_days: 7,
        time_limit_s: 5.0,
        products,
      });
      setPhase("solving");
      const opt = await apiClient.optimizeDecision(scn.scenario_id, { idempotencyKey: `ui-opt-${scn.scenario_id}` });
      setDecision(opt);
      setDecisionInputs(snapshotKey);
      setStep(3);
    } catch (err) {
      setRunError({
        status: err instanceof ApiClientError ? err.status : undefined,
        message: err instanceof Error ? err.message : "Échec de l'optimisation.",
      });
    } finally {
      setPhase("idle");
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Décisions"
        code="D01"
        title="Réapprovisionnement"
        description="Préparer une recommandation de commande sous contrainte budgétaire, puis la soumettre à validation humaine."
        actions={
          <Link href="/decisions" className="inline-flex h-10 items-center gap-2 rounded-[10px] border border-line-2 bg-surface px-4 text-sm font-semibold text-ink hover:bg-surface-2">
            File de validation
            <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        }
      />

      <Notice tone="brand" title="Aucune commande n'est transmise automatiquement">
        Chaque recommandation est enregistrée au statut « En attente de validation » et doit être approuvée ou rejetée par une personne habilitée.
        Les montants sont validés et calculés côté serveur, au centime près.
      </Notice>

      <Stepper step={step} onStep={(i) => canGo(i) && setStep(i)} canGo={canGo} />

      <div ref={bodyRef}>
        {!forecastMeta ? (
          <LoadingBlock className="h-[360px]" />
        ) : step === 0 ? (
          <Panel title="1 · Périmètre du scénario" subtitle="Site, date d'origine des prévisions et enveloppe budgétaire.">
            <div className="grid gap-5 md:grid-cols-2">
              <Field label="Site" htmlFor="d01-site">
                <select id="d01-site" className="field field-select" value={site} onChange={(e) => setSiteId(e.target.value)}>
                  {sites.length === 0 && <option value="">{allSitesLabel(session?.sites, "Aucun site publié")}</option>}
                  {sites.map((s) => (
                    <option key={s} value={s}>
                      {siteLabel(s)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Origine des prévisions" htmlFor="d01-origin" hint="Prévisions 7 jours publiées à cette date.">
                <select id="d01-origin" className="field field-select" value={org} onChange={(e) => setOrigin(e.target.value)}>
                  {origins.map((o) => (
                    <option key={o} value={o}>
                      {formatBusinessDate(o)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Budget plafond (MAD)" htmlFor="d01-budget" hint="Montant décimal exact, 2 décimales maximum." error={!budgetValid ? "Saisissez un montant positif, par exemple 2500.00." : undefined} badge="Hypothèse">
                <input id="d01-budget" inputMode="decimal" className="field num" value={budget} onChange={(e) => setBudget(e.target.value)} aria-invalid={!budgetValid || undefined} />
              </Field>
              <Field label="Clé d'allocation budgétaire" htmlFor="d01-key" hint="Regroupe les décisions partageant la même enveloppe." badge="Hypothèse">
                <input id="d01-key" className="field" value={allocKey} onChange={(e) => setAllocKey(e.target.value)} />
              </Field>
            </div>
            <StepNav next={() => setStep(1)} nextDisabled={!canGo(1)} />
          </Panel>
        ) : step === 1 ? (
          <Panel
            title="2 · Produits et contraintes"
            subtitle={`Six premiers produits prévus pour ${siteLabel(site)} à l'origine du ${formatBusinessDate(org)}.`}
            bodyClassName="p-0"
          >
            <div className="px-5 pb-4 sm:px-6">
              <Notice tone="warning" title="Valeurs de démonstration à vérifier">
                Coûts, stocks, délais, MOQ, multiples et priorités sont des <strong>hypothèses du scénario de démonstration</strong>, pas des données
                opérationnelles. Remplacez-les par vos valeurs avant de lancer l&apos;optimisation.
              </Notice>
            </div>
            {weekly.error ? (
              <div className="px-5 pb-5 sm:px-6">
                <ErrorState status={weekly.error.status} message={weekly.error.message} onRetry={weekly.reload} />
              </div>
            ) : !weekly.data ? (
              <LoadingBlock className="mx-5 mb-5 h-[300px] border-0 shadow-none" />
            ) : (
              <div className="scroll-area overflow-x-auto">
                <table className="data-table min-w-[1080px]" data-stack>
                  <caption className="sr-only">Contraintes opérationnelles par produit</caption>
                  <thead>
                    <tr>
                      <th scope="col">Produit</th>
                      <th scope="col" className="text-right">Prévision 7 j</th>
                      <th scope="col">Coût unitaire (MAD)</th>
                      <th scope="col">Stock dispo.</th>
                      <th scope="col">Réceptions</th>
                      <th scope="col">Réservations</th>
                      <th scope="col">Stock sécurité</th>
                      <th scope="col">Délai (j)</th>
                      <th scope="col">MOQ</th>
                      <th scope="col">Multiple</th>
                      <th scope="col">Priorité</th>
                      <th scope="col">Inclus</th>
                    </tr>
                  </thead>
                  <tbody>
                    {products.map((p, i) => {
                      const f = forecastByProduct.get(p.product_id);
                      const errs = productErrors[i];
                      const num = (key: keyof OperationalProductInput, label: string, min = 0) => (
                        <input
                          type="number"
                          min={min}
                          step={1}
                          aria-label={`${label} — ${p.product_id}`}
                          aria-invalid={errs.length > 0 || undefined}
                          className="field num h-9 w-20 px-2 text-right"
                          value={String(p[key])}
                          onChange={(e) => update(i, { [key]: e.target.value === "" ? NaN : Number(e.target.value) } as Partial<OperationalProductInput>)}
                        />
                      );
                      return (
                        <tr key={p.product_id} className={cx(!p.is_eligible && "opacity-55")}>
                          <td>
                            <span className="font-semibold text-ink">{p.product_id}</span>
                            {f && <span className="block text-[11px] text-ink-3">{eligibilityLabel(f.eligibility_status)}</span>}
                            {errs.length > 0 && <span className="block text-[11px] font-semibold text-critical-ink">À corriger : {errs.join(", ")}</span>}
                          </td>
                          <td data-label="Prévision 7 j" className="num text-right font-semibold">{f ? `${formatDecimal(f.predicted_7d_quantity, 1)} u` : "—"}</td>
                          <td data-label="Coût unitaire (MAD)">
                            <input
                              inputMode="decimal"
                              aria-label={`Coût unitaire — ${p.product_id}`}
                              aria-invalid={!MONEY_RE.test(p.unit_acquisition_cost.trim()) || undefined}
                              className="field num h-9 w-24 px-2 text-right"
                              value={p.unit_acquisition_cost}
                              onChange={(e) => update(i, { unit_acquisition_cost: e.target.value })}
                            />
                          </td>
                          <td data-label="Stock dispo.">{num("available_inventory", "Stock disponible")}</td>
                          <td data-label="Réceptions">{num("expected_receipts", "Réceptions attendues")}</td>
                          <td data-label="Réservations">{num("reserved_units", "Unités réservées")}</td>
                          <td data-label="Stock sécurité">{num("safety_stock_units", "Stock de sécurité")}</td>
                          <td data-label="Délai (j)">{num("lead_time_days", "Délai")}</td>
                          <td data-label="MOQ">{num("moq_units", "MOQ")}</td>
                          <td data-label="Multiple">{num("order_multiple", "Multiple de commande", 1)}</td>
                          <td data-label="Priorité">
                            <select
                              aria-label={`Priorité — ${p.product_id}`}
                              className="field field-select h-9 w-32 py-0"
                              value={p.product_priority_tier}
                              onChange={(e) => update(i, { product_priority_tier: e.target.value as "A" | "B" | "C" })}
                            >
                              {(["A", "B", "C"] as const).map((t) => (
                                <option key={t} value={t}>
                                  {PRIORITY_LABELS[t]}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td data-label="Inclus">
                            <input
                              type="checkbox"
                              aria-label={`Inclure ${p.product_id}`}
                              className="h-4 w-4 accent-[var(--stk-indigo)]"
                              checked={p.is_eligible}
                              onChange={(e) => update(i, { is_eligible: e.target.checked })}
                            />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <div className="px-5 pb-5 sm:px-6">
              <StepNav back={() => setStep(0)} next={() => setStep(2)} nextDisabled={!canGo(2)} />
            </div>
          </Panel>
        ) : step === 2 ? (
          <Panel title="3 · Optimisation" subtitle="Vérifiez le scénario puis lancez le solveur (limite de 5 secondes).">
            <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
              <KeyValue
                items={[
                  { k: "Site", v: siteLabel(site) },
                  { k: "Origine des prévisions", v: formatBusinessDate(org) },
                  { k: "Budget plafond", v: MONEY_RE.test(budget.trim()) ? formatCurrency(budget.trim(), "MAD") : budget },
                  { k: "Clé d'allocation", v: allocKey, mono: true },
                  { k: "Produits inclus", v: `${formatInt(products.filter((p) => p.is_eligible).length)} / ${formatInt(products.length)}` },
                  { k: "Âge maximal des prévisions", v: "7 jours" },
                ]}
              />
              <div className="rounded-[14px] border border-line bg-surface-2 p-5">
                {decision && !resultStale ? (
                  <p className="flex items-start gap-2 text-sm text-ink-2">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-healthy" aria-hidden />
                    Ce scénario a déjà été optimisé (décision {decision.decision_id}). Modifiez une hypothèse pour en calculer un nouveau.
                  </p>
                ) : resultStale ? (
                  <p className="flex items-start gap-2 text-sm text-ink-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
                    Les hypothèses ont changé depuis la dernière optimisation : un nouveau scénario et une nouvelle décision seront enregistrés.
                  </p>
                ) : (
                  <p className="text-sm text-ink-2">Le lancement enregistre un scénario, puis une décision en attente de validation.</p>
                )}
                <Button className="mt-4 w-full" size="lg" onClick={run} disabled={phase !== "idle" || !canGo(2)} aria-describedby="d01-run-status">
                  {phase === "idle" ? (
                    decision && !resultStale ? (
                      <>
                        Voir les recommandations <ArrowRight className="h-4 w-4" aria-hidden />
                      </>
                    ) : (
                      <>
                        <Play className="h-4 w-4" aria-hidden /> Lancer l&apos;optimisation
                      </>
                    )
                  ) : (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                      {phase === "scenario" ? "Enregistrement du scénario…" : "Résolution en cours…"}
                    </>
                  )}
                </Button>
                <p id="d01-run-status" role="status" className="sr-only">
                  {phase === "scenario" ? "Enregistrement du scénario" : phase === "solving" ? "Résolution en cours" : ""}
                </p>
              </div>
            </div>
            {runError && (
              <div className="mt-5">
                <ErrorState status={runError.status} message={runError.message} />
              </div>
            )}
            <StepNav back={() => setStep(1)} />
          </Panel>
        ) : step === 3 && decision ? (
          <Recommendations decision={decision} stale={resultStale} onBack={() => setStep(2)} onNext={() => setStep(4)} />
        ) : step === 4 && decision ? (
          <Panel title="5 · Validation" subtitle="La décision est enregistrée et attend une validation humaine.">
            <div className="grid gap-6 lg:grid-cols-[1fr_1.1fr]">
              <div className="space-y-4">
                <StatusPill tone={approvalStatus(decision.approval_status).tone}>{approvalStatus(decision.approval_status).label}</StatusPill>
                <KeyValue
                  columns={1}
                  items={[
                    { k: "Décision", v: decision.decision_id, mono: true },
                    { k: "Scénario", v: decision.scenario_id, mono: true },
                    { k: "Empreinte de la recommandation", v: shortHash(decision.recommendation_digest, 16), mono: true },
                    { k: "Enregistrée le", v: formatIsoDateTimeFr(decision.created_at) },
                  ]}
                />
              </div>
              <div className="rounded-[14px] border border-cyan-300/25 bg-lavender-2 p-5">
                <p className="flex items-center gap-2 text-sm font-bold text-midnight">
                  <ShieldCheck className="h-4 w-4 text-indigo" aria-hidden /> Étape suivante
                </p>
                <p className="mt-2 text-sm leading-relaxed text-ink-2">
                  Une personne ayant le rôle d&apos;approbateur examine la recommandation exacte (même empreinte) et l&apos;approuve ou la rejette avec
                  un motif. L&apos;historique est conservé dans le journal d&apos;audit.
                </p>
                <Link
                  href={`/decisions?id=${encodeURIComponent(decision.decision_id)}`}
                  className="mt-4 inline-flex h-10 items-center gap-2 rounded-[10px] bg-indigo px-4 text-sm font-semibold text-white hover:bg-indigo-strong"
                >
                  Ouvrir dans la file de validation <ArrowRight className="h-4 w-4" aria-hidden />
                </Link>
              </div>
            </div>
            <StepNav back={() => setStep(3)} />
          </Panel>
        ) : null}
      </div>
    </div>
  );
}

function Stepper({ step, onStep, canGo }: { step: number; onStep: (i: number) => void; canGo: (i: number) => boolean }) {
  return (
    <nav aria-label="Étapes du scénario" data-reveal>
      <ol className="grid grid-cols-5 gap-2">
        {STEPS.map((label, i) => {
          const done = i < step;
          const current = i === step;
          const enabled = canGo(i);
          return (
            <li key={label} className="min-w-0">
              <button
                type="button"
                onClick={() => onStep(i)}
                disabled={!enabled}
                aria-current={current ? "step" : undefined}
                className={cx(
                  "group flex w-full flex-col items-start gap-2 rounded-[12px] border px-3 py-2.5 text-left transition-colors disabled:cursor-not-allowed",
                  current ? "border-indigo bg-surface-2 shadow-[var(--stk-shadow-1)]" : done ? "border-line bg-surface hover:border-cyan-300/35" : "border-transparent bg-transparent"
                )}
              >
                <span className="flex items-center gap-2">
                  <span
                    className={cx(
                      "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-bold",
                      current ? "bg-indigo text-white" : done ? "bg-healthy text-white" : "bg-sunken text-ink-3"
                    )}
                  >
                    {done ? <Check className="h-3.5 w-3.5" aria-hidden /> : i + 1}
                  </span>
                  <span className={cx("hidden truncate text-[12.5px] font-semibold md:block", current ? "text-ink" : "text-ink-3")}>{label}</span>
                </span>
                <span className="sr-only md:hidden">{label}</span>
                <span aria-hidden className={cx("h-1 w-full rounded-full", done ? "bg-healthy" : current ? "bg-indigo" : "bg-sunken")} />
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function StepNav({ back, next, nextDisabled }: { back?: () => void; next?: () => void; nextDisabled?: boolean }) {
  return (
    <div className="mt-6 flex items-center justify-between gap-3 border-t border-line pt-4">
      {back ? (
        <Button variant="ghost" onClick={back}>
          <ArrowLeft className="h-4 w-4" aria-hidden /> Précédent
        </Button>
      ) : (
        <span />
      )}
      {next && (
        <Button onClick={next} disabled={nextDisabled}>
          Continuer <ArrowRight className="h-4 w-4" aria-hidden />
        </Button>
      )}
    </div>
  );
}

function Field({
  label,
  htmlFor,
  hint,
  error,
  badge,
  children,
}: {
  label: string;
  htmlFor: string;
  hint?: string;
  error?: string;
  badge?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label htmlFor={htmlFor} className="mb-1.5 flex items-center gap-2 text-[12.5px] font-semibold text-ink-2">
        {label}
        {badge && <span className="rounded bg-warning-soft px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-warning-ink">{badge}</span>}
      </label>
      {children}
      {error ? (
        <p role="alert" className="mt-1.5 text-[12px] font-semibold text-critical-ink">
          {error}
        </p>
      ) : hint ? (
        <p className="mt-1.5 text-[12px] text-ink-3">{hint}</p>
      ) : null}
    </div>
  );
}

function Recommendations({ decision, stale, onBack, onNext }: { decision: OptimizeDecisionResponse; stale: boolean; onBack: () => void; onNext: () => void }) {
  const res = decision.result;
  const st = solverStatus(res.status);
  const spentRatio = Number(res.total_budget) > 0 ? Number(res.total_expenditure) / Number(res.total_budget) : 0;
  const tableRef = useRef<HTMLDivElement>(null);
  useGSAP(
    () => {
      if (!tableRef.current || prefersReducedMotion()) return;
      gsap.fromTo(
        tableRef.current.querySelectorAll("tbody tr"),
        { opacity: 0, y: 8 },
        { opacity: 1, y: 0, duration: DUR.component, ease: EASE.out, stagger: STAGGER.tight, delay: 0.15, clearProps: "transform,opacity" }
      );
    },
    { scope: tableRef, dependencies: [decision.decision_id] }
  );
  return (
    <Panel title="4 · Recommandations" subtitle={`Décision ${decision.decision_id} · ${formatInt(res.recommendations.length)} produits`}>
      {stale && (
        <Notice tone="warning" className="mb-5">
          Ces recommandations correspondent aux hypothèses précédentes. Revenez à l&apos;étape 3 pour optimiser le scénario modifié.
        </Notice>
      )}
      {decision.idempotent_replay && (
        <Notice tone="info" className="mb-5">
          Résultat déjà enregistré pour ce scénario : la décision existante est réaffichée, aucune nouvelle décision n&apos;a été créée.
        </Notice>
      )}
      <div className="grid gap-5 lg:grid-cols-4">
        <div className="lg:col-span-2">
          <p className="text-[12.5px] font-semibold text-ink-3">Budget engagé</p>
          <p className="num mt-2 text-[34px] font-extrabold leading-none tracking-[-0.03em] text-midnight">{formatCurrency(res.total_expenditure, res.currency)}</p>
          <div className="mt-3">
            <RatioBar value={spentRatio} max={1} tone="brand" label="Part du budget engagée" height={8} />
          </div>
          <p className="num mt-2 text-xs text-ink-3">
            sur {formatCurrency(res.total_budget, res.currency)} · reste {formatCurrency(res.remaining_budget, res.currency)}
          </p>
        </div>
        <Metric size="md" label="Unités recommandées" value={formatInt(res.total_recommended_units)} caption={`Besoin net ${formatInt(res.total_net_requirement_units)} u`} />
        <Metric size="md" label="Besoin non couvert" value={formatInt(res.total_remaining_uncovered_units)} unit="u" tone={res.total_remaining_uncovered_units > 0 ? "critical" : "healthy"} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-ink-3">
        <StatusPill tone={st.tone}>{st.label}</StatusPill>
        <span>Écart d&apos;optimalité {res.optimality_gap == null ? "—" : `${formatDecimal(res.optimality_gap * 100, 4)} %`}</span>
        <span>· {formatDecimal(res.solve_time_ms, 1)} ms</span>
        <span>· {res.solver_name}</span>
      </div>

      <div ref={tableRef} className="scroll-area mt-6 overflow-x-auto">
        <table className="data-table min-w-[960px]" data-stack>
          <caption className="sr-only">Recommandations de commande par produit</caption>
          <thead>
            <tr>
              <th scope="col">Rang</th>
              <th scope="col">Produit</th>
              <th scope="col" className="text-right">Prévision</th>
              <th scope="col" className="text-right">Besoin net</th>
              <th scope="col" className="text-right">Quantité recommandée</th>
              <th scope="col" className="text-right">Non couvert</th>
              <th scope="col" className="text-right">Coût de ligne</th>
              <th scope="col">Explications</th>
            </tr>
          </thead>
          <tbody>
            {res.recommendations
              .slice()
              .sort((a, b) => a.priority_rank - b.priority_rank)
              .map((r) => (
                <tr key={r.product_id}>
                  <td data-label="Rang" className="num font-bold text-ink-3">#{r.priority_rank}</td>
                  <td>
                    <span className="font-semibold text-ink">{r.product_id}</span>
                    <span className="block text-[11px] text-ink-3">{PRIORITY_LABELS[r.priority_tier] ?? r.priority_tier}</span>
                    {r.censoring_warning && (
                      <span className="mt-0.5 inline-flex items-center gap-1 text-[11px] font-semibold text-warning-ink">
                        <AlertTriangle className="h-3 w-3" aria-hidden /> Prévision censurée par des ruptures
                      </span>
                    )}
                  </td>
                  <td data-label="Prévision" className="num text-right">{formatDecimal(r.forecast_demand_units, 1)}</td>
                  <td data-label="Besoin net" className="num text-right">{formatInt(r.net_requirement_units)}</td>
                  <td data-label="Quantité recommandée" className="num text-right text-[15px] font-bold text-midnight">
                    {formatInt(r.recommended_order_qty)}
                    {r.recommended_order_date && <span className="block text-xs">Commande le {r.recommended_order_date}</span>}
                  </td>
                  <td data-label="Non couvert" className={cx("num text-right", r.remaining_uncovered_units > 0 && "font-semibold text-critical-ink")}>{formatInt(r.remaining_uncovered_units)}</td>
                  <td data-label="Coût de ligne" className="num whitespace-nowrap text-right">{formatCurrency(r.estimated_line_cost, r.currency)}</td>
                  <td data-label="Explications" data-wide className="max-w-[320px]">
                    <ul className="space-y-0.5 text-[11.5px] leading-snug text-ink-3">
                      {r.stock_position_units !== undefined && (
                        <li>Position de stock {formatInt(r.stock_position_units)} u · {formatInt(r.available_inventory)} disponibles + {formatInt(r.expected_receipts)} attendues − {formatInt(r.reserved_units)} réservées</li>
                      )}
                      {r.reference_reorder_qty !== undefined && <li>Besoin de référence {formatInt(r.reference_reorder_qty)} u avant contraintes</li>}
                      {r.constraint_explanations.slice(0, 3).map((x, i) => (
                        <li key={i}>{x}</li>
                      ))}
                    </ul>
                    {!!r.warnings?.length && (
                      <ul className="mt-1 space-y-0.5 text-[11.5px] text-warning-ink">
                        {r.warnings.map((warning) => <li key={warning}>{warning.replaceAll("_", " ")}</li>)}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      {res.excluded_products && res.excluded_products.length > 0 && (
        <p className="mt-3 text-xs text-ink-3">
          Exclus : {res.excluded_products.map((e) => `${e.product_id} (${e.reason})`).join(", ")}
        </p>
      )}
      <StepNav back={onBack} next={onNext} />
    </Panel>
  );
}
