"use client";

import React, { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useSession } from "@/components/SessionContext";
import { useWorkspace } from "@/components/WorkspaceContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import { CHART, ChartFrame, Legend, axisProps, gridProps, tooltipContent } from "@/components/ui/charts";
import {
  EmptyState,
  ErrorState,
  FilterSelect,
  LoadingBlock,
  Metric,
  Notice,
  PageHeader,
  Panel,
  SegmentedControl,
  StatusPill,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatDecimal, formatInt, formatSignedRatio } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { SEASON_ORDER, allSitesLabel, authorizedSites, categoryLabel, modelLabel, seasonLabel, siteLabel } from "@/lib/labels";
import type { ForecastModelMetricItem, ForecastSeasonalItem } from "@/lib/types";

type Filter = "all" | "disagree" | "both";

const COLOR = { both: CHART.indigo, regOnly: CHART.sky, clsOnly: CHART.violet, none: "#c9cddc" };

function agreementKey(r: ForecastSeasonalItem): keyof typeof COLOR {
  const reg = r.regression_derived_increase_flag;
  const cls = r.classification_increase_flag === true;
  if (reg && cls) return "both";
  if (reg) return "regOnly";
  if (cls) return "clsOnly";
  return "none";
}

export default function SeasonalForecastPage() {
  const { session, selectedDataset } = useSession();
  const { forecastMeta } = useWorkspace();
  const ds = selectedDataset || undefined;
  const [siteId, setSiteId] = useState("");
  const [season, setSeason] = useState("");
  const [filter, setFilter] = useState<Filter>("all");

  // 160 series for the demo tenant (20 products × 2 sites × 4 seasons): one request at the API maximum (200).
  const seasonal = useApi(
    (s) => apiClient.getForecastsSeasonal({ dataset: ds, site_id: siteId || undefined, target_season: season || undefined, limit: 200, offset: 0 }, s),
    [ds, siteId, season],
    !!session
  );
  const models = useApi((s) => apiClient.getForecastModels(ds, s), [ds], !!session);
  const scope = usePageReveal(!!seasonal.data);

  const items = useMemo(() => seasonal.data?.items ?? [], [seasonal.data]);
  const total = seasonal.data?.total_count ?? 0;
  const threshold = seasonal.data?.experimental_threshold_pct ?? 0.2;

  const counts = useMemo(() => {
    const c = { both: 0, regOnly: 0, clsOnly: 0, none: 0, unknown: 0 };
    for (const r of items) {
      if (r.classification_increase_flag === null) c.unknown++;
      c[agreementKey(r)]++;
    }
    return c;
  }, [items]);

  const visible = useMemo(() => {
    const base = filter === "disagree" ? items.filter((r) => r.models_agree === false) : filter === "both" ? items.filter((r) => agreementKey(r) === "both") : items;
    return base.slice().sort((a, b) => (b.predicted_seasonal_uplift_pct ?? -Infinity) - (a.predicted_seasonal_uplift_pct ?? -Infinity));
  }, [items, filter]);

  const chartRows = visible.slice(0, 20).map((r) => ({
    key: `${r.product_id} · ${siteLabel(r.site_id).replace("Site simulé ", "S")} · ${seasonLabel(r.target_season)}`,
    uplift: r.predicted_seasonal_uplift_pct === null ? 0 : r.predicted_seasonal_uplift_pct * 100,
    agree: agreementKey(r),
    raw: r,
  }));

  const byName = (n: string) => models.data?.items.find((m) => m.model_name === n);
  const reg = byName("p02_rf_regressor");
  const cls = byName("p02_logistic_classifier");
  const rfCls = byName("p02_rf_classifier");

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Intelligence prédictive"
        code="P02"
        title="Prévisions saisonnières"
        description="Quels produits devraient connaître une hausse marquée de la demande à la prochaine saison ? Deux modèles indépendants, comparés."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <FilterSelect label="Site" value={siteId} onChange={setSiteId} allLabel={allSitesLabel(session?.sites)} options={authorizedSites(session?.sites, forecastMeta?.available_sites).map((s) => ({ value: s, label: siteLabel(s) }))} />
            <FilterSelect label="Saison" value={season} onChange={setSeason} allLabel="Toutes" options={SEASON_ORDER.map((s) => ({ value: s, label: seasonLabel(s) }))} />
          </div>
        }
      />

      <DataContext
        provenance={seasonal.data ? { dataset: seasonal.data.dataset, snapshot_id: seasonal.data.snapshot_id, is_simulated: seasonal.data.is_simulated, tenant_id: session?.tenant_id } : seasonal.error ? null : undefined}
        scope={scopeLabel(session, siteId, season ? seasonLabel(season) : undefined)}
        extra={[{ k: "Exécution MLflow P02", v: forecastMeta?.p02_mlflow_run_id ?? "—" }]}
      />

      <Notice tone="warning" title="Seuil expérimental et historique court">
        Une hausse est signalée à partir de <strong>+{formatDecimal(threshold * 100, 1)} %</strong> de demande journalière par rapport à la saison de référence.
        Ce seuil est expérimental et l&apos;historique ne couvre que trois cycles annuels synthétiques (2023-2025). Le score du classifieur est un{" "}
        <strong>score brut non calibré</strong> : ce n&apos;est pas une probabilité.
      </Notice>

      {seasonal.error ? (
        <ErrorState status={seasonal.error.status} message={seasonal.error.message} onRetry={seasonal.reload} />
      ) : !seasonal.data ? (
        <LoadingBlock className="h-[460px]" />
      ) : items.length === 0 ? (
        <EmptyState title="Aucune série pour ces filtres" description="Retirez un filtre pour élargir l'analyse." />
      ) : (
        <div aria-busy={seasonal.loading} className={cx("space-y-6", seasonal.loading && "opacity-60")}>
          {items.length < total && (
            <Notice tone="warning">
              Affichage partiel : {formatInt(items.length)} séries chargées sur {formatInt(total)}. Les comptes ci-dessous portent uniquement sur les séries chargées.
            </Notice>
          )}

          <div className="grid gap-5 xl:grid-cols-12">
            <Panel className="xl:col-span-5" title="Accord entre les deux modèles" subtitle={`${formatInt(items.length)} séries évaluées sur ${formatInt(total)} publiées pour ce périmètre.`}>
              <AgreementMatrix counts={counts} />
            </Panel>
            <Panel
              className="xl:col-span-7"
              title="Hausse prévue par la régression"
              subtitle={`20 premières séries ${filter === "disagree" ? "en désaccord" : filter === "both" ? "signalées par les deux modèles" : ""} par hausse prévue ; la ligne marque le seuil expérimental.`}
            >
              {chartRows.length === 0 ? (
                <p className="text-sm text-ink-3">Aucune série pour cette vue.</p>
              ) : (
                <ChartFrame
                  caption="Hausse saisonnière prévue par série, avec le seuil expérimental"
                  height={Math.max(280, chartRows.length * 26)}
                  legend={
                    <Legend
                      items={[
                        { label: "Les deux modèles", color: COLOR.both },
                        { label: "Régression seule", color: COLOR.regOnly },
                        { label: "Classifieur seul", color: COLOR.clsOnly },
                        { label: "Aucun", color: COLOR.none },
                      ]}
                    />
                  }
                  table={{
                    columns: ["Série", "Hausse prévue", "Signal"],
                    rows: chartRows.map((r) => [r.key, formatSignedRatio(r.raw.predicted_seasonal_uplift_pct), agreementText(r.agree)]),
                  }}
                >
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartRows} layout="vertical" margin={{ top: 0, right: 16, left: 4, bottom: 0 }}>
                      <CartesianGrid {...gridProps} horizontal={false} vertical />
                      <XAxis type="number" {...axisProps} tickFormatter={(v: number) => `${v > 0 ? "+" : ""}${v.toLocaleString("fr-FR")} %`} />
                      <YAxis type="category" dataKey="key" {...axisProps} width={170} interval={0} />
                      <ReferenceLine x={threshold * 100} stroke={CHART.midnight} strokeDasharray="4 3" label={{ value: "Seuil", position: "top", fill: CHART.axis, fontSize: 11 }} />
                      <ReferenceLine x={0} stroke={CHART.axis} />
                      <Tooltip
                        cursor={{ fill: "rgba(75,59,208,0.05)" }}
                        content={tooltipContent((p) => {
                          const r = (p[0]?.payload as { raw?: ForecastSeasonalItem } | undefined)?.raw;
                          if (!r) return [];
                          return [
                            { label: "Hausse prévue", value: formatSignedRatio(r.predicted_seasonal_uplift_pct) },
                            { label: "Score brut classifieur", value: r.classification_raw_score === null ? "—" : formatDecimal(r.classification_raw_score, 4) },
                            { label: "Signal", value: agreementText(agreementKey(r)) },
                          ];
                        })}
                      />
                      <Bar dataKey="uplift" radius={[0, 4, 4, 0]} isAnimationActive={false} maxBarSize={14}>
                        {chartRows.map((r) => (
                          <Cell key={r.key} fill={COLOR[r.agree]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </ChartFrame>
              )}
            </Panel>
          </div>

          <Panel
            title="Toutes les séries"
            subtitle="Triées par hausse prévue. Les deux signaux sont présentés côte à côte, sans être fusionnés."
            actions={
              <SegmentedControl<Filter>
                ariaLabel="Filtrer les séries"
                size="sm"
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: `Toutes (${formatInt(items.length)})` },
                  { value: "both", label: `Hausse confirmée (${formatInt(counts.both)})` },
                  { value: "disagree", label: `Désaccords (${formatInt(items.filter((r) => r.models_agree === false).length)})` },
                ]}
              />
            }
            bodyClassName="p-0"
          >
            <div className="scroll-area max-h-[620px] overflow-auto">
              <table className="data-table" data-stack>
                <caption className="sr-only">Prévisions saisonnières par produit, site et saison</caption>
                <thead>
                  <tr>
                    <th scope="col">Produit</th>
                    <th scope="col">Site</th>
                    <th scope="col">Saison cible</th>
                    <th scope="col" className="text-right">Référence (u/j)</th>
                    <th scope="col" className="text-right">Prévue (u/j)</th>
                    <th scope="col" className="text-right">Hausse prévue</th>
                    <th scope="col">Régression</th>
                    <th scope="col">Classifieur</th>
                    <th scope="col" className="text-right" title="Score brut non calibré, ce n'est pas une probabilité">Score brut</th>
                    <th scope="col">Accord</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((r) => (
                    <tr key={`${r.site_id}-${r.product_id}-${r.target_year}-${r.target_season}`}>
                      <td>
                        <span className="font-semibold text-ink">{r.product_id}</span>
                        <span className="block text-[11.5px] text-ink-3">{categoryLabel(r.category_id)}</span>
                      </td>
                      <td data-label="Site" className="whitespace-nowrap">{siteLabel(r.site_id)}</td>
                      <td data-label="Saison cible" className="whitespace-nowrap">
                        {seasonLabel(r.target_season)} {r.target_year}
                      </td>
                      <td data-label="Référence (u/j)" className="num text-right">{r.reference_demand_daily === null ? "—" : formatDecimal(r.reference_demand_daily, 2)}</td>
                      <td data-label="Prévue (u/j)" className="num text-right">{r.predicted_seasonal_demand_daily === null ? "—" : formatDecimal(r.predicted_seasonal_demand_daily, 2)}</td>
                      <td data-label="Hausse prévue" className="num text-right font-semibold">{formatSignedRatio(r.predicted_seasonal_uplift_pct)}</td>
                      <td data-label="Régression">
                        <StatusPill tone={r.regression_derived_increase_flag ? "brand" : "neutral"}>{r.regression_derived_increase_flag ? "Hausse" : "Pas de hausse"}</StatusPill>
                      </td>
                      <td data-label="Classifieur">
                        {r.classification_increase_flag === null ? (
                          <StatusPill tone="neutral">Indisponible</StatusPill>
                        ) : (
                          <StatusPill tone={r.classification_increase_flag ? "brand" : "neutral"}>{r.classification_increase_flag ? "Hausse" : "Pas de hausse"}</StatusPill>
                        )}
                      </td>
                      <td data-label="Score brut (non calibré)" className="num text-right text-ink-2">{r.classification_raw_score === null ? "—" : formatDecimal(r.classification_raw_score, 4)}</td>
                      <td data-label="Accord">
                        {r.models_agree === null ? (
                          <span className="text-ink-3">—</span>
                        ) : r.models_agree ? (
                          <span className="text-[12.5px] font-semibold text-healthy-ink">Accord</span>
                        ) : (
                          <span className="text-[12.5px] font-semibold text-blue-ink" title={r.disagreement_note ?? undefined}>
                            Désaccord
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      )}

      <Panel title="Modèles évalués sur le test figé 2025" subtitle="Chaque métrique est rattachée au modèle qui l'a produite ; évaluation historique sur données synthétiques.">
        {models.error ? (
          <ErrorState status={models.error.status} message={models.error.message} onRetry={models.reload} />
        ) : !models.data ? (
          <LoadingBlock className="h-[160px] border-0 shadow-none" />
        ) : (
          <div className="grid gap-5 lg:grid-cols-3">
            <ModelCard
              m={reg}
              role="Régression retenue"
              tone="brand"
              metrics={[
                { label: "MAE", value: formatDecimal(reg?.mae, 4), unit: "u/j" },
                { label: "RMSE", value: formatDecimal(reg?.rmse, 4), unit: "u/j" },
                { label: "F1 du signal dérivé", value: formatDecimal(reg?.f1, 4) },
              ]}
              note="Prévoit la demande journalière de la saison ; la hausse est signalée au-delà du seuil expérimental."
            />
            <ModelCard
              m={cls}
              role="Classifieur retenu"
              tone="brand"
              metrics={[
                { label: "F1", value: formatDecimal(cls?.f1, 4) },
                { label: "PR-AUC", value: formatDecimal(cls?.pr_auc, 4) },
              ]}
              note="Produit un score brut non calibré et un signal de hausse ; le score n'est pas une probabilité."
            />
            <ModelCard
              m={rfCls}
              role="Classifieur évalué, non retenu"
              tone="neutral"
              metrics={[
                { label: "F1", value: formatDecimal(rfCls?.f1, 4) },
                { label: "PR-AUC", value: formatDecimal(rfCls?.pr_auc, 4) },
              ]}
              note="Présenté pour transparence ; ses métriques ne s'appliquent pas au classifieur retenu."
            />
          </div>
        )}
      </Panel>
    </div>
  );
}

function agreementText(k: keyof typeof COLOR): string {
  return k === "both" ? "Les deux modèles signalent une hausse" : k === "regOnly" ? "Régression seule" : k === "clsOnly" ? "Classifieur seul" : "Aucun signal de hausse";
}

function AgreementMatrix({ counts }: { counts: { both: number; regOnly: number; clsOnly: number; none: number; unknown: number } }) {
  const cell = (n: number, label: string, color: string, strong?: boolean) => (
    <div className={cx("rounded-[12px] border p-4", strong ? "border-cyan-300/30 bg-lavender-2" : "border-line bg-surface-2")}>
      <p className="flex items-center gap-1.5 text-[12px] font-semibold text-ink-3">
        <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: color }} />
        {label}
      </p>
      <p className="num mt-2 text-[28px] font-extrabold leading-none text-midnight">{formatInt(n)}</p>
    </div>
  );
  return (
    <div>
      {/* sr-only on a wrapper: a <table> cannot shrink to the 1px sr-only box and would widen the page on phones. */}
      <div className="sr-only">
      <table>
        <caption>Tableau croisé des signaux de hausse</caption>
        <thead>
          <tr>
            <th scope="col">Régression</th>
            <th scope="col">Classifieur : hausse</th>
            <th scope="col">Classifieur : pas de hausse</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Hausse</th>
            <td>{counts.both}</td>
            <td>{counts.regOnly}</td>
          </tr>
          <tr>
            <th scope="row">Pas de hausse</th>
            <td>{counts.clsOnly}</td>
            <td>{counts.none}</td>
          </tr>
        </tbody>
      </table>
      </div>
      <div aria-hidden className="grid grid-cols-[auto_1fr_1fr] gap-2.5">
        <span />
        <p className="text-center text-[11px] font-bold uppercase tracking-[0.08em] text-ink-3">Classifieur : hausse</p>
        <p className="text-center text-[11px] font-bold uppercase tracking-[0.08em] text-ink-3">Classifieur : non</p>
        <p className="self-center text-[11px] font-bold uppercase tracking-[0.08em] text-ink-3 [writing-mode:vertical-rl] rotate-180">Régr. : hausse</p>
        {cell(counts.both, "Hausse confirmée", COLOR.both, true)}
        {cell(counts.regOnly, "Régression seule", COLOR.regOnly)}
        <p className="self-center text-[11px] font-bold uppercase tracking-[0.08em] text-ink-3 [writing-mode:vertical-rl] rotate-180">Régr. : non</p>
        {cell(counts.clsOnly, "Classifieur seul", COLOR.clsOnly)}
        {cell(counts.none, "Aucun signal", COLOR.none)}
      </div>
      {counts.unknown > 0 && <p className="mt-3 text-xs text-ink-3">{formatInt(counts.unknown)} séries sans signal du classifieur.</p>}
      <p className="mt-4 text-xs leading-relaxed text-ink-3">
        Les cases « seule » sont les désaccords : à examiner avant toute décision, aucun modèle ne fait foi à lui seul.
      </p>
    </div>
  );
}

function ModelCard({
  m,
  role,
  tone,
  metrics,
  note,
}: {
  m: ForecastModelMetricItem | undefined;
  role: string;
  tone: "brand" | "neutral";
  metrics: Array<{ label: string; value: string; unit?: string }>;
  note: string;
}) {
  return (
    <div className={cx("rounded-[14px] border p-5", tone === "brand" ? "border-line bg-surface" : "border-dashed border-line-2 bg-surface-2")}>
      <StatusPill tone={tone}>{role}</StatusPill>
      <p className="mt-3 text-[15px] font-bold text-midnight">{m ? modelLabel(m.model_name) : "Modèle indisponible"}</p>
      <p className="font-mono text-[11px] text-ink-3">{m?.model_name ?? "—"}</p>
      <div className="mt-4 grid grid-cols-2 gap-4">
        {metrics.map((x) => (
          <Metric key={x.label} size="sm" label={x.label} value={m ? x.value : "—"} unit={x.unit} />
        ))}
      </div>
      <p className="mt-4 text-xs leading-relaxed text-ink-3">{note}</p>
    </div>
  );
}
