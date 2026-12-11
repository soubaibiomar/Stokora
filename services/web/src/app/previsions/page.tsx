"use client";

import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { CHART, ChartFrame, axisProps, gridProps, tooltipContent } from "@/components/ui/charts";
import {
  EmptyState,
  ErrorState,
  FilterSelect,
  KeyValue,
  LoadingBlock,
  Metric,
  Notice,
  PageHeader,
  Panel,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatBusinessDate, formatDecimal, formatInt, formatWeekday, shortHash } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { categoryLabel, eligibilityLabel, horizonLabel, modelLabel, siteLabel } from "@/lib/labels";

/**
 * Documented evaluation facts (locked 2025 synthetic test, P01 evaluation report). They are not served by the API,
 * so they are shown verbatim with their source rather than recomputed.
 */
const P01_BASELINE_MAE = 3.6606;
const CENSORED = { maeStockout: 10.5988, maeNoStockout: 2.9181, wapeStockout: "119,73 %" };

export default function ForecastPage() {
  const { session, selectedDataset } = useSession();
  const { forecastMeta } = useWorkspace();
  const ds = selectedDataset || undefined;
  const sites = useMemo(
    () => (forecastMeta?.available_sites ?? []).filter((s) => !session || session.sites.length === 0 || session.sites.includes(s)),
    [forecastMeta, session]
  );
  const origins = forecastMeta?.latest_complete_origins ?? [];
  const [siteId, setSiteId] = useState("");
  const [origin, setOrigin] = useState("");
  const [product, setProduct] = useState("");
  const site = siteId || sites[0] || "";
  const org = origin || origins[0] || "";

  const models = useApi((s) => apiClient.getForecastModels(ds, s), [ds], !!session);
  const weekly = useApi(
    (s) => apiClient.getForecastsWeekly({ dataset: ds, site_id: site || undefined, forecast_origin: org, limit: 50 }, s),
    [ds, site, org],
    !!session && !!org
  );
  const weeklyItems = useMemo(
    () => (weekly.data?.items ?? []).slice().sort((a, b) => b.predicted_7d_quantity - a.predicted_7d_quantity),
    [weekly.data]
  );
  const activeProduct = product && weeklyItems.some((w) => w.product_id === product) ? product : weeklyItems[0]?.product_id ?? "";
  const daily = useApi(
    (s) => apiClient.getForecastsDaily({ dataset: ds, site_id: site || undefined, product_id: activeProduct, forecast_origin: org, limit: 14 }, s),
    [ds, site, org, activeProduct],
    !!session && !!org && !!activeProduct
  );
  const scope = usePageReveal(!!weekly.data);

  useEffect(() => setProduct(""), [site, org]);

  const p01 = models.data?.items.find((m) => m.model_role === "selected_7d_forecaster") ?? models.data?.items.find((m) => m.model_name === "mllib_gbt_regressor");
  const improvement = p01?.mae != null ? (P01_BASELINE_MAE - p01.mae) / P01_BASELINE_MAE : null;
  const activeWeekly = weeklyItems.find((w) => w.product_id === activeProduct) ?? null;
  const dailyRows = (daily.data?.items ?? [])
    .slice()
    .sort((a, b) => a.horizon_day - b.horizon_day)
    .map((d) => ({ day: `J+${d.horizon_day}`, date: d.target_date, qty: d.predicted_quantity }));
  const complete = weeklyItems.filter((w) => w.horizon_completeness === "complete_7d");
  const total7d = complete.reduce((a, w) => a + w.predicted_7d_quantity, 0);

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Intelligence prédictive"
        code="P01"
        title="Prévisions 7 jours"
        description="Ventes observables prévues jour par jour, par produit et par site, à partir d'une date d'origine."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <FilterSelect label="Site" value={site} onChange={setSiteId} options={sites.map((s) => ({ value: s, label: siteLabel(s) }))} />
            <FilterSelect
              label="Origine de prévision"
              value={org}
              onChange={setOrigin}
              options={origins.map((o) => ({ value: o, label: formatBusinessDate(o) }))}
            />
          </div>
        }
      />

      <DataContext
        provenance={
          weekly.data
            ? { dataset: weekly.data.dataset, snapshot_id: weekly.data.snapshot_id, is_simulated: weekly.data.is_simulated, tenant_id: session?.tenant_id }
            : weekly.error
              ? null
              : undefined
        }
        scope={scopeLabel(session?.tenant_id, site)}
        businessDate={org ? formatBusinessDate(org) : undefined}
        extra={[
          { k: "Modèle", v: activeWeekly?.model_name ?? p01?.model_name ?? "—" },
          { k: "Exécution MLflow", v: activeWeekly?.mlflow_run_id ?? forecastMeta?.p01_mlflow_run_id ?? "—" },
          { k: "Contrat de variables", v: forecastMeta?.feature_contract_version ?? "—" },
        ]}
      />

      <Notice tone="warning" title="Cible prévue : ventes observées, pas la demande réelle">
        Les jours de rupture censurent la demande : sur ces jours, l&apos;erreur atteint{" "}
        <strong>{formatDecimal(CENSORED.maeStockout, 4)} unités de MAE</strong> (WAPE {CENSORED.wapeStockout}) contre{" "}
        <strong>{formatDecimal(CENSORED.maeNoStockout, 4)}</strong> hors rupture. Utilisez ces prévisions avec prudence pour les produits
        souvent en rupture.
      </Notice>

      {weekly.error ? (
        <ErrorState status={weekly.error.status} message={weekly.error.message} onRetry={weekly.reload} />
      ) : !org && forecastMeta ? (
        <EmptyState title="Aucune origine de prévision complète" description="Aucun horizon complet de 7 jours n'est publié pour cet espace." />
      ) : !weekly.data ? (
        <LoadingBlock className="h-[460px]" />
      ) : weeklyItems.length === 0 ? (
        <EmptyState title="Aucune prévision pour ce site" description="Les horizons incomplets ne sont jamais additionnés ; choisissez une autre origine." />
      ) : (
        <div aria-busy={weekly.loading} className={cx("space-y-6", weekly.loading && "opacity-60")}>
          <div className="grid gap-5 xl:grid-cols-12">
            <Panel
              className="xl:col-span-8"
              title={
                <span className="flex flex-wrap items-center gap-2">
                  Prévision journalière · {activeProduct}
                  {activeWeekly && <span className="text-[13px] font-medium text-ink-3">{categoryLabel(activeWeekly.category_id)}</span>}
                </span>
              }
              subtitle={`Origine ${formatBusinessDate(org)} · ${siteLabel(site)} · valeurs ponctuelles du modèle, sans lissage ni intervalle.`}
            >
              {daily.error ? (
                <ErrorState status={daily.error.status} message={daily.error.message} onRetry={daily.reload} />
              ) : !daily.data ? (
                <LoadingBlock className="h-[300px] border-0 shadow-none" />
              ) : (
                <ChartFrame
                  caption={`Prévision journalière de ${activeProduct} sur 7 jours`}
                  height={320}
                  table={{
                    columns: ["Jour", "Date", "Quantité prévue (unités)"],
                    rows: dailyRows.map((r) => [r.day, `${formatWeekday(r.date)} ${formatBusinessDate(r.date)}`, formatDecimal(r.qty, 2)]),
                  }}
                >
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={dailyRows} margin={{ top: 12, right: 12, left: -10, bottom: 0 }}>
                      <CartesianGrid {...gridProps} />
                      <XAxis dataKey="day" {...axisProps} tickFormatter={(d: string, i: number) => `${d} · ${formatWeekday(dailyRows[i]?.date ?? "")}`} />
                      <YAxis {...axisProps} width={48} tickFormatter={(v: number) => v.toLocaleString("fr-FR")} />
                      <Tooltip
                        cursor={{ stroke: CHART.muted, strokeDasharray: "3 3" }}
                        content={tooltipContent(
                          (p) => [{ label: "Quantité prévue", value: `${formatDecimal(Number(p[0]?.value ?? 0), 2)} unités`, color: CHART.indigo }],
                          (l, p) => {
                            const date = (p[0]?.payload as { date?: string } | undefined)?.date ?? "";
                            return `${l} · ${formatWeekday(date)} ${formatBusinessDate(date)}`;
                          }
                        )}
                      />
                      <Line
                        type="linear"
                        dataKey="qty"
                        stroke={CHART.indigo}
                        strokeWidth={2.5}
                        dot={{ r: 4, fill: "#fff", stroke: CHART.indigo, strokeWidth: 2 }}
                        activeDot={{ r: 6 }}
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </ChartFrame>
              )}
            </Panel>

            <div className="flex flex-col gap-5 xl:col-span-4">
              <Panel title="Synthèse du produit">
                {activeWeekly ? (
                  <div className="space-y-5">
                    <Metric size="lg" label="Total prévu sur 7 jours" value={formatDecimal(activeWeekly.predicted_7d_quantity, 1)} unit="unités" />
                    <div className="flex flex-wrap gap-2">
                      <StatusPill tone={activeWeekly.horizon_completeness === "complete_7d" ? "healthy" : "warning"}>
                        {horizonLabel(activeWeekly.horizon_completeness)} · {activeWeekly.horizon_days_present}/{activeWeekly.horizon_days} j
                      </StatusPill>
                      <StatusPill tone={activeWeekly.eligibility_status === "eligible" ? "brand" : "neutral"}>{eligibilityLabel(activeWeekly.eligibility_status)}</StatusPill>
                    </div>
                    <KeyValue
                      columns={1}
                      items={[
                        { k: "Modèle", v: modelLabel(activeWeekly.model_name) },
                        { k: "Cible", v: "Ventes observées servies" },
                        { k: "Exécution", v: shortHash(activeWeekly.mlflow_run_id), mono: true },
                      ]}
                    />
                  </div>
                ) : (
                  <p className="text-sm text-ink-3">Sélectionnez un produit.</p>
                )}
              </Panel>
              <Panel title="Site sélectionné">
                <Metric size="md" label="Somme des horizons complets" value={formatDecimal(total7d, 1)} unit="unités" caption={`${formatInt(complete.length)} produits à horizon complet (7/7 jours) ; les horizons incomplets ne sont pas additionnés.`} />
              </Panel>
            </div>
          </div>

          <Panel title="Prévision 7 jours par produit" subtitle="Cliquez sur une barre ou un produit pour afficher sa courbe journalière.">
            <ChartFrame
              caption="Total prévu sur 7 jours par produit"
              height={Math.max(260, weeklyItems.length * 26)}
              table={{
                columns: ["Produit", "Total 7 jours (unités)", "Horizon"],
                rows: weeklyItems.map((w) => [w.product_id, formatDecimal(w.predicted_7d_quantity, 1), horizonLabel(w.horizon_completeness)]),
              }}
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={weeklyItems} layout="vertical" margin={{ top: 0, right: 16, left: 4, bottom: 0 }}>
                  <CartesianGrid {...gridProps} horizontal={false} vertical />
                  <XAxis type="number" {...axisProps} tickFormatter={(v: number) => v.toLocaleString("fr-FR")} />
                  <YAxis type="category" dataKey="product_id" {...axisProps} width={72} />
                  <Tooltip
                    cursor={{ fill: "rgba(75,59,208,0.06)" }}
                    content={tooltipContent(
                      (p) => [{ label: "Total 7 jours", value: `${formatDecimal(Number(p[0]?.value ?? 0), 1)} unités` }],
                      (l) => String(l)
                    )}
                  />
                  <Bar
                    dataKey="predicted_7d_quantity"
                    radius={[0, 4, 4, 0]}
                    isAnimationActive={false}
                    maxBarSize={18}
                    cursor="pointer"
                    onClick={(d: unknown) => {
                      const id = (d as { product_id?: string; payload?: { product_id?: string } })?.payload?.product_id ?? (d as { product_id?: string })?.product_id;
                      if (id) setProduct(id);
                    }}
                  >
                    {weeklyItems.map((w) => (
                      <Cell key={w.product_id} fill={w.product_id === activeProduct ? CHART.indigo : "#c4bff2"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </ChartFrame>
            <div className="mt-4 flex flex-wrap gap-1.5" role="group" aria-label="Choisir un produit">
              {weeklyItems.map((w) => (
                <button
                  key={w.product_id}
                  type="button"
                  onClick={() => setProduct(w.product_id)}
                  aria-pressed={w.product_id === activeProduct}
                  className={cx(
                    "rounded-full border px-2.5 py-1 text-xs font-semibold transition-colors",
                    w.product_id === activeProduct ? "border-indigo bg-indigo text-white" : "border-line-2 text-ink-2 hover:border-indigo hover:text-indigo"
                  )}
                >
                  {w.product_id}
                </button>
              ))}
            </div>
          </Panel>
        </div>
      )}

      <Panel
        title="Qualité du modèle sur le test figé 2025"
        subtitle="Évaluation historique sur données synthétiques ; ce n'est pas une garantie de production."
      >
        {models.error ? (
          <ErrorState status={models.error.status} message={models.error.message} onRetry={models.reload} />
        ) : !p01 ? (
          <LoadingBlock className="h-[140px] border-0 shadow-none" />
        ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-5 md:grid-cols-5">
              <Metric size="md" label="MAE" value={formatDecimal(p01.mae, 4)} unit="unités" caption="Erreur absolue moyenne par jour" />
              <Metric size="md" label="WAPE" value={p01.wape == null ? "—" : `${formatDecimal(p01.wape * 100, 2)} %`} caption="Erreur relative pondérée — ce n'est pas un taux de précision" />
              <Metric size="md" label="RMSE" value={formatDecimal(p01.rmse, 4)} unit="unités" caption="Pénalise davantage les grosses erreurs" />
              <Metric size="md" label="MASE" value={formatDecimal(p01.mase, 4)} caption="< 1 : meilleur que la référence naïve" />
              <Metric
                size="md"
                label="Gain de MAE"
                value={improvement == null ? "—" : `${formatDecimal(improvement * 100, 2)} %`}
                tone="healthy"
                caption={`Par rapport à la meilleure référence (MAE ${formatDecimal(P01_BASELINE_MAE, 4)})`}
              />
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
              <StatusPill tone="brand">{modelLabel(p01.model_name)}</StatusPill>
              <span>Jeu : {p01.split === "test_2025_locked" ? "test 2025 verrouillé, non utilisé pour le réglage" : p01.split}</span>
              <span className="inline-flex items-center gap-1">
                <AlertTriangle className="h-3.5 w-3.5 text-warning" aria-hidden /> Données simulées
              </span>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}
