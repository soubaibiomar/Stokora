"use client";

/**
 * FreshRetailNet-LT — données réelles validées (Gold) et prévisions issues du pipeline réel.
 * Tout chiffre vient du serveur (/api/v1/frn/*), lui-même gardé par le registre des jeux de données.
 * Unité : indice de ventes normalisé par l'éditeur — ni quantités, ni chiffre d'affaires.
 */

import { useCallback, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiClient } from "@/lib/api-client";
import { useApi } from "@/lib/hooks";
import type { FrnMetric, FrnTable } from "@/lib/frn-types";
import { axisProps, CHART, ChartFrame, gridProps } from "@/components/ui/charts";
import {
  EmptyState,
  ErrorState,
  FilterSelect,
  KeyValue,
  LoadingBlock,
  Notice,
  PageHeader,
  Panel,
  StatusPill,
} from "@/components/ui/primitives";
import { formatBusinessDate, formatDecimal, formatInt, formatMonth, formatRatePct, shortHash } from "@/lib/format";

const UNIT = "indice normalisé";

const LIFECYCLE_FR: Record<string, string> = {
  complete: "Complète (aucune date manquante)",
  incomplete_full_span_with_gaps: "Toute la période, avec trous",
  newly_introduced: "Introduite en cours de période",
  discontinued_or_suspended: "Arrêtée ou suspendue",
  introduced_then_discontinued_or_suspended: "Introduite puis arrêtée",
};

const PIPELINE_FR: Array<[string, string]> = [
  ["dataset_verified", "Jeu de données vérifié"],
  ["runtime_cleared", "Runtime de traitement autorisé"],
  ["bronze_available", "Bronze disponible"],
  ["silver_available", "Silver disponible"],
  ["gold_published", "Gold publié"],
  ["forecasts_available", "Prévisions disponibles"],
  ["historical_replay_available", "Rejeu historique Kafka"],
];

const STATE_FR: Record<string, { label: string; tone: "healthy" | "warning" | "critical" | "neutral" }> = {
  PASS: { label: "Validé", tone: "healthy" },
  PARTIAL: { label: "Partiel", tone: "warning" },
  FAIL: { label: "Échec", tone: "critical" },
  BLOCKED: { label: "Bloqué", tone: "critical" },
  "NOT TESTED": { label: "Non testé", tone: "neutral" },
  PLANNED: { label: "Planifié", tone: "neutral" },
  "N/A": { label: "Sans objet", tone: "neutral" },
};

const ELIGIBILITY_FR: Record<string, string> = {
  ELIGIBLE: "Éligibles",
  ABSENT_AT_CUTOFF: "Absentes à l'origine",
  SHORT_TENURE: "Historique < 28 jours",
  INSUFFICIENT_OBSERVED_HISTORY: "Moins de 28 jours observés",
};

const METHOD_FR: Record<string, string> = {
  naive: "Naïf (J-1)",
  seasonal_naive: "Naïf saisonnier (J-7)",
  moving_average_28: "Moyenne mobile 28 j",
  mllib_gbt: "Spark MLlib — GBT",
  mllib_rf: "Spark MLlib — forêt aléatoire",
};

function col(table: FrnTable, name: string): number {
  return table.columns.indexOf(name);
}

function DailyChart({ rows }: { rows: Array<[string, number, number]> }) {
  const data = rows.map(([d, s, n]) => ({ d, s, n }));
  return (
    <ChartFrame
      caption={`Ventes journalières observées (${UNIT}). Une date absente n'est pas une vente nulle.`}
      height={260}
      table={{
        columns: ["Date", `Ventes (${UNIT})`, "Observations"],
        rows: rows.slice(-60).map(([d, s, n]) => [formatBusinessDate(d), formatDecimal(s, 2), formatInt(n)]),
      }}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid {...gridProps} />
          <XAxis dataKey="d" {...axisProps} minTickGap={48} tickFormatter={(d: string) => formatBusinessDate(d, false)} />
          <YAxis {...axisProps} width={56} />
          <Tooltip
            formatter={(v) => [formatDecimal(Number(v), 2), `Ventes (${UNIT})`]}
            labelFormatter={(d) => formatBusinessDate(String(d))}
          />
          <Line type="monotone" dataKey="s" stroke={CHART.indigo} dot={false} strokeWidth={1.6} isAnimationActive={false} connectNulls={false} />
        </LineChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

function MetricsTable({ metrics, selected }: { metrics: Record<string, FrnMetric>; selected: string }) {
  const methods = Object.keys(metrics);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[12.5px]">
        <caption className="sr-only">Métriques de validation par méthode</caption>
        <thead>
          <tr className="text-ink-3">
            <th scope="col" className="py-2 pr-4 font-semibold">Méthode</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">Points</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">MAE</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">RMSE</th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">WAPE</th>
            <th scope="col" className="py-2 text-right font-semibold">MASE</th>
          </tr>
        </thead>
        <tbody>
          {methods.map((m) => {
            const v = metrics[m];
            return (
              <tr key={m} className="border-t border-line">
                <th scope="row" className="py-2 pr-4 font-semibold text-ink">
                  {METHOD_FR[m] ?? m} {m === selected ? <StatusPill tone="brand">retenue (pli A)</StatusPill> : null}
                </th>
                <td className="py-2 pr-4 text-right tabular-nums">{formatInt(v.n)}</td>
                <td className="py-2 pr-4 text-right tabular-nums">{v.mae == null ? "—" : formatDecimal(v.mae, 4)}</td>
                <td className="py-2 pr-4 text-right tabular-nums">{v.rmse == null ? "—" : formatDecimal(v.rmse, 4)}</td>
                <td className="py-2 pr-4 text-right tabular-nums">{v.wape == null ? "—" : formatRatePct(v.wape, 2)}</td>
                <td className="py-2 text-right tabular-nums">{v.mase == null ? "—" : formatDecimal(v.mase, 4)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function SimpleTable({ table, columns, limit = 25 }: { table: FrnTable; columns: Array<{ key: string; label: string; fmt?: (v: unknown) => string }>; limit?: number }) {
  if (!table.rows.length) return <EmptyState title="Aucune ligne" description="Cette table publiée est vide pour la charge de travail courante." />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[12.5px]">
        <thead>
          <tr className="text-ink-3">
            {columns.map((c) => (
              <th key={c.key} scope="col" className="py-2 pr-4 font-semibold">{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.slice(0, limit).map((r, i) => (
            <tr key={i} className="border-t border-line">
              {columns.map((c) => {
                const v = r[col(table, c.key)];
                return (
                  <td key={c.key} className="py-2 pr-4 tabular-nums">{c.fmt ? c.fmt(v) : String(v ?? "—")}</td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function RealDataPage() {
  const [category, setCategory] = useState("");
  const [city, setCity] = useState("");
  const overview = useApi((s) => apiClient.getFrnOverview(s), []);
  const daily = useApi(
    (s) => apiClient.getFrnDaily({ first_category_id: category ? Number(category) : null, city_id: city ? Number(city) : null }, s),
    [category, city]
  );
  const rankings = useApi((s) => apiClient.getFrnRankings(s), []);
  const forecasts = useApi((s) => apiClient.getFrnForecasts(s), []);
  const catalogue = useApi((s) => apiClient.getDatasetCatalogue(s), []);
  const setCat = useCallback((v: string) => { setCategory(v); if (v) setCity(""); }, []);
  const setCit = useCallback((v: string) => { setCity(v); if (v) setCategory(""); }, []);

  const options = useMemo(() => {
    const o = overview.data;
    if (!o) return { cats: [], cities: [] };
    const ci = col(o.category_stockout, "first_category_id");
    const ti = col(o.city_stockout, "city_id");
    return {
      cats: o.category_stockout.rows.map((r) => ({ value: String(r[ci]), label: `Catégorie ${r[ci]}` })),
      cities: o.city_stockout.rows.map((r) => ({ value: String(r[ti]), label: `Ville ${r[ti]}` })),
    };
  }, [overview.data]);

  if (overview.loading && !overview.data) return <LoadingBlock label="Chargement des données réelles validées" />;
  if (overview.error) {
    const blocked = overview.error.status === 409;
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Données réelles" title="FreshRetailNet-LT" description="Données réelles anonymisées, publiées par Dingdong Inc." />
        {blocked ? (
          <Notice tone="warning" title="Capacité non disponible">
            Le serveur indique que les données Gold de cette source ne sont pas publiées ou que le runtime n'est pas autorisé.
            Aucune valeur n'est affichée.
          </Notice>
        ) : (
          <ErrorState status={overview.error.status} message={overview.error.message} onRetry={overview.reload} />
        )}
      </div>
    );
  }
  const o = overview.data!;
  const c = o.completeness;
  const totalCens = Object.values(o.observed.censoring_classes).reduce((a, b) => a + b, 0);
  const monthly = o.monthly_stockout;
  const fc = forecasts.data?.forecasts;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Données réelles — FreshRetailNet-LT"
        title="Ventes, ruptures et prévisions observées"
        description={`Charge de travail ${o.workload} · ${formatInt(o.observed.series)} séries · ${formatInt(o.observed.observations)} observations · ${formatBusinessDate(o.observed.window[0])} → ${formatBusinessDate(o.observed.window[1])}`}
      />
      <Notice tone="info" title="Lecture des chiffres">
        <ul className="list-disc space-y-1 pl-5">
          {o.notes_fr.map((n) => <li key={n}>{n}</li>)}
        </ul>
      </Notice>

      <Panel title="État du pipeline" subtitle="Chaque capacité a son propre état, fourni par le serveur (registre des jeux de données)">
        {catalogue.error ? (
          <ErrorState status={catalogue.error.status} message={catalogue.error.message} onRetry={catalogue.reload} />
        ) : !catalogue.data ? (
          <LoadingBlock label="Chargement de l'état du pipeline" />
        ) : (
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {PIPELINE_FR.map(([key, label]) => {
              const entry = catalogue.data!.datasets.find((d) => d.identity === "freshretailnet_lt");
              const state = entry?.pipeline_states?.[key] ?? "NOT TESTED";
              const s = STATE_FR[state] ?? STATE_FR["NOT TESTED"];
              return (
                <li key={key} className="flex items-center justify-between gap-2 rounded-[12px] border border-line px-3 py-2 text-[12.5px]">
                  <span className="text-ink-2">{label}</span>
                  <StatusPill tone={s.tone}>{s.label}</StatusPill>
                </li>
              );
            })}
          </ul>
        )}
        <p className="mt-3 text-[12px] text-ink-3">
          Le rejeu historique réémet des observations passées dans Kafka ; il ne s&apos;agit pas d&apos;une capture de
          changements (CDC) d&apos;une base transactionnelle.
        </p>
      </Panel>

      <Panel title="Complétude et cycle de vie" subtitle="Grille séries × jours de la fenêtre d'entraînement (données observées vs manquantes)">
        <KeyValue
          columns={3}
          items={[
            { k: "Cellules de la grille", v: formatInt(c.grid_cells) },
            { k: "Observées", v: `${formatInt(c.observed)} (${formatRatePct(c.observed / c.grid_cells, 1)})` },
            { k: "Manquantes (jamais comptées à zéro)", v: formatInt(c.missing) },
            { k: "dont internes à la vie de la série", v: formatInt(c.internal_missing) },
            { k: "avant la première observation", v: formatInt(c.before_first) },
            { k: "après la dernière observation", v: formatInt(c.after_last) },
          ]}
        />
        <div className="mt-5 grid gap-2 sm:grid-cols-2">
          {Object.entries(o.lifecycle).map(([k, v]) => (
            <div key={k} className="flex items-center justify-between rounded-[12px] border border-line px-3 py-2 text-[12.5px]">
              <span className="text-ink-2">{LIFECYCLE_FR[k] ?? k}</span>
              <span className="font-semibold tabular-nums text-ink">{formatInt(v)}</span>
            </div>
          ))}
        </div>
      </Panel>

      <Panel title="Ruptures observées" subtitle="Une journée en rupture (≥ 1 h sur la fenêtre commerciale) rend la vente censurée : borne basse de la demande">
        <KeyValue
          columns={3}
          items={[
            { k: "Jours avec rupture", v: formatInt(o.observed.silver_stockout_days) },
            { k: "Partiellement censurés", v: `${formatInt(o.observed.censoring_classes.partially_censored ?? 0)} (${formatRatePct((o.observed.censoring_classes.partially_censored ?? 0) / totalCens, 1)})` },
            { k: "Entièrement en rupture", v: formatInt(o.observed.censoring_classes.fully_censored_business_window ?? 0) },
          ]}
        />
        <div className="mt-4">
          <SimpleTable
            table={monthly}
            limit={40}
            columns={[
              { key: "year_month", label: "Mois", fmt: (v) => formatMonth(String(v), "short") },
              { key: "observed_days", label: "Jours observés", fmt: (v) => formatInt(v as number) },
              { key: "stockout_frequency", label: "Fréquence de rupture", fmt: (v) => formatRatePct(v as number, 1) },
              { key: "availability_rate_business", label: "Disponibilité (heures)", fmt: (v) => formatRatePct(v as number, 1) },
            ]}
          />
        </div>
      </Panel>

      <Panel
        title="Ventes journalières"
        subtitle={`Somme des ventes observées (${UNIT})`}
        actions={
          <div className="flex flex-wrap gap-3">
            <FilterSelect label="Catégorie" value={category} onChange={setCat} options={options.cats} allLabel="Toutes" />
            <FilterSelect label="Ville" value={city} onChange={setCit} options={options.cities} allLabel="Toutes" />
          </div>
        }
      >
        {daily.error ? (
          <ErrorState status={daily.error.status} message={daily.error.message} onRetry={daily.reload} />
        ) : daily.loading && !daily.data ? (
          <LoadingBlock label="Chargement de la série" />
        ) : daily.data && daily.data.rows.length ? (
          <DailyChart rows={daily.data.rows} />
        ) : (
          <EmptyState title="Aucune observation" description="Aucune vente observée pour ce filtre dans la charge de travail publiée." />
        )}
      </Panel>

      <Panel title="Classements observés" subtitle="Magasins et produits par ventes normalisées cumulées ; chemins de catégories complets">
        {rankings.error ? (
          <ErrorState status={rankings.error.status} message={rankings.error.message} onRetry={rankings.reload} />
        ) : !rankings.data ? (
          <LoadingBlock label="Chargement des classements" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-2">
            <SimpleTable
              table={rankings.data.top_stores}
              limit={10}
              columns={[
                { key: "store_id", label: "Magasin" },
                { key: "city_id", label: "Ville" },
                { key: "sales_normalized", label: `Ventes (${UNIT})`, fmt: (v) => formatDecimal(v as number, 1) },
                { key: "stockout_frequency", label: "Rupture", fmt: (v) => formatRatePct(v as number, 1) },
              ]}
            />
            <SimpleTable
              table={rankings.data.top_products}
              limit={10}
              columns={[
                { key: "product_id", label: "Produit" },
                { key: "category_path_key", label: "Chemin de catégorie" },
                { key: "sales_normalized", label: `Ventes (${UNIT})`, fmt: (v) => formatDecimal(v as number, 1) },
                { key: "stockout_frequency", label: "Rupture", fmt: (v) => formatRatePct(v as number, 1) },
              ]}
            />
            {rankings.data.shared_level3_paths.rows.length ? (
              <div className="lg:col-span-2">
                <Notice tone="brand" title="Catégorie de niveau 3 partagée par plusieurs chemins">
                  Ces identifiants apparaissent sous plusieurs parents ; chaque chemin complet est compté séparément, sans double comptage.
                </Notice>
                <div className="mt-3">
                  <SimpleTable
                    table={rankings.data.shared_level3_paths}
                    columns={[
                      { key: "category_path_key", label: "Chemin complet" },
                      { key: "third_category_id", label: "Niveau 3" },
                      { key: "parent_paths", label: "Chemins parents" },
                      { key: "products", label: "Produits" },
                    ]}
                  />
                </div>
              </div>
            ) : null}
          </div>
        )}
      </Panel>

      <Panel title="Prévisions à 7 jours (Spark MLlib)" subtitle="Validation chronologique ; la semaine de test verrouillée n'est jamais lue">
        {forecasts.error ? (
          forecasts.error.status === 409 ? (
            <Notice tone="warning" title="Prévisions non disponibles">Le serveur n'a pas encore publié de prévision validée pour cette source.</Notice>
          ) : (
            <ErrorState status={forecasts.error.status} message={forecasts.error.message} onRetry={forecasts.reload} />
          )
        ) : !fc ? (
          <LoadingBlock label="Chargement des prévisions" />
        ) : (
          <div className="space-y-5">
            <KeyValue
              columns={3}
              items={[
                { k: "Méthode retenue (WAPE, pli A)", v: METHOD_FR[fc.method] ?? fc.method },
                { k: "Meilleure référence (pli A)", v: METHOD_FR[fc.best_baseline_fold_a] ?? fc.best_baseline_fold_a },
                {
                  k: "MLlib meilleur que la référence sur les 2 plis",
                  v: Object.entries(fc.ml_beats_best_baseline_on_both_folds)
                    .map(([m, b]) => `${METHOD_FR[m] ?? m} : ${b ? "oui" : "non"}`)
                    .join(" · "),
                },
              ]}
            />
            {Object.entries(fc.folds).map(([fold, f]) => (
              <div key={fold}>
                <h3 className="mb-2 text-[13px] font-bold text-midnight">
                  Pli {fold} — origine {formatBusinessDate(f.validation_cutoff)} · {formatInt(f.validation_series)} séries évaluées
                </h3>
                {f.eligibility_at_h1 ? (
                  <p className="mb-2 text-[12px] text-ink-3">
                    Éligibilité série × origine sur les 17 origines du pli (16 d&apos;entraînement + validation) :{" "}
                    {Object.entries(f.eligibility_at_h1)
                      .map(([k, v]) => `${ELIGIBILITY_FR[k] ?? k} ${formatInt(v)}`)
                      .join(" · ")}
                    {" · "}séries évaluées à l&apos;origine de validation (7 jours cibles observés) : {formatInt(f.validation_series)}
                  </p>
                ) : null}
                <MetricsTable metrics={f.overall} selected={fc.method} />
              </div>
            ))}
            <SimpleTable
              table={fc.latest_by_date}
              columns={[
                { key: "target_date", label: "Date cible (semaine verrouillée)", fmt: (v) => formatBusinessDate(String(v)) },
                { key: "forecast_total", label: `Prévision cumulée (${UNIT})`, fmt: (v) => formatDecimal(v as number, 1) },
                { key: "series", label: "Séries prévues", fmt: (v) => formatInt(v as number) },
              ]}
            />
            <p className="text-[12px] text-ink-3">
              Statut : prévision émise, cibles verrouillées (évaluation finale selon le protocole contrôlé).
              {fc.mlflow_experiment ? ` Expérience MLflow : ${fc.mlflow_experiment}.` : null}
            </p>
          </div>
        )}
      </Panel>

      <p className="text-[11.5px] text-ink-3">
        Source : {o.attribution} · révision {shortHash(o.source_revision, 8)} · instantané {shortHash(o.snapshot_sha256, 12)} · autorité : serveur
      </p>
    </div>
  );
}
