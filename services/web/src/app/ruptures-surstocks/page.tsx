"use client";

import React, { Suspense, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PackageX, Warehouse } from "lucide-react";
import { useSession } from "@/components/SessionContext";
import { DataContext, scopeLabel } from "@/components/ui/DataContext";
import {
  ActiveFilters,
  Button,
  EmptyState,
  ErrorState,
  FilterSelect,
  LoadingBlock,
  Metric,
  Notice,
  PageHeader,
  Panel,
  RatioBar,
  SegmentedControl,
  cx,
} from "@/components/ui/primitives";
import { apiClient } from "@/lib/api-client";
import { formatCurrency, formatDecimal, formatInt, formatRatePct } from "@/lib/format";
import { useApi, usePageReveal } from "@/lib/hooks";
import { allSitesLabel, authorizedSites, categoryLabel, siteLabel } from "@/lib/labels";
import type { StockRiskRow } from "@/lib/types";

type View = "ruptures" | "surstocks";

function RiskPageInner() {
  const router = useRouter();
  const params = useSearchParams();
  const view: View = params.get("vue") === "surstocks" ? "surstocks" : "ruptures";
  const { session, selectedDataset } = useSession();
  const ds = selectedDataset || undefined;
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");

  const setView = (v: View) => router.replace(v === "surstocks" ? "/ruptures-surstocks?vue=surstocks" : "/ruptures-surstocks", { scroll: false });

  const filters = useApi((s) => apiClient.getFilters(ds, s), [ds], !!session);
  // The mart holds one row per product × site (40 rows for the demo tenant): fetch the whole authorised population once.
  const q = { dataset: ds, site_id: siteId || undefined, category_id: categoryId || undefined, limit: 200, offset: 0 };
  const risk = useApi(
    (s) => (view === "ruptures" ? apiClient.getStockouts(q, s) : apiClient.getOverstock(q, s)),
    [ds, view, siteId, categoryId],
    !!session
  );
  const scope = usePageReveal(!!risk.data);
  const isStockout = view === "ruptures";
  const alertType = isStockout ? "rupture_et_risque" : "surstock";
  const alerts = useApi((s) => apiClient.getRiskAlerts({ ...q, alert_type: alertType, limit: 10 }, s),
    [ds, siteId, categoryId, alertType], !!session);
  const episodes = useApi((s) => apiClient.getStockoutEpisodes({ ...q, limit: 1 }, s),
    [ds, siteId, categoryId, isStockout], !!session && isStockout);

  const bySite = useMemo(() => {
    const m = new Map<string, StockRiskRow[]>();
    for (const r of risk.data?.items ?? []) {
      const l = m.get(r.site_id) ?? [];
      l.push(r);
      m.set(r.site_id, l);
    }
    for (const l of m.values()) l.sort((a, b) => (isStockout ? a.stockout_rank - b.stockout_rank : a.overstock_rank - b.overstock_rank));
    return Array.from(m.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [risk.data, isStockout]);

  const total = risk.data?.pagination.total_count ?? 0;
  const loaded = risk.data?.items.length ?? 0;

  const chips = [
    ...(siteId ? [{ key: "site", label: siteLabel(siteId), onClear: () => setSiteId("") }] : []),
    ...(categoryId ? [{ key: "cat", label: categoryLabel(categoryId), onClear: () => setCategoryId("") }] : []),
  ];

  return (
    <div ref={scope} className="space-y-6">
      <PageHeader
        eyebrow="Analytique"
        code="A01"
        title="Ruptures et surstocks"
        description="Produits les plus exposés, classés séparément pour chaque site sur toute la période observée."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <FilterSelect label="Site" value={siteId} onChange={setSiteId} allLabel={allSitesLabel(session?.sites)} options={authorizedSites(session?.sites, filters.data?.sites).map((s) => ({ value: s, label: siteLabel(s) }))} />
            <a className="inline-flex h-10 items-center rounded border border-line px-4 text-sm"
              href={`/api/proxy/api/v1/exports/alerts.csv?${new URLSearchParams({
                alert_type: alertType,
                ...(ds ? { dataset: ds } : {}), ...(siteId ? { site_id: siteId } : {}),
                ...(categoryId ? { category_id: categoryId } : {}),
              })}`}>Exporter les alertes</a>
            <FilterSelect label="Catégorie" value={categoryId} onChange={setCategoryId} allLabel="Toutes" options={(filters.data?.categories ?? []).map((c) => ({ value: c, label: categoryLabel(c) }))} />
          </div>
        }
      />

      <div data-reveal className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl<View>
          ariaLabel="Type de risque"
          idPrefix="risk"
          value={view}
          onChange={setView}
          options={[
            { value: "ruptures", label: <span className="flex items-center gap-1.5"><PackageX className="h-4 w-4" aria-hidden />Ruptures</span>, tone: "critical" },
            { value: "surstocks", label: <span className="flex items-center gap-1.5"><Warehouse className="h-4 w-4" aria-hidden />Surstocks</span>, tone: "warning" },
          ]}
        />
        <ActiveFilters items={chips} onClearAll={() => { setSiteId(""); setCategoryId(""); }} />
      </div>

      <DataContext
        provenance={risk.error ? null : (risk.data ?? undefined)}
        scope={scopeLabel(session, siteId, categoryId ? categoryLabel(categoryId) : undefined)}
        extra={risk.data ? [{ k: "Dimension de classement", v: risk.data.ranking_dimension }] : undefined}
      />

      <Notice tone="info" title="Lecture des rangs">
        Le rang est calculé à l&apos;intérieur de chaque site. Deux produits peuvent donc être « n°1 », un par site : les
        classements sont présentés côte à côte, jamais mélangés dans une même liste.
      </Notice>

      {isStockout && (
        <Panel title="Épisodes de rupture" subtitle="Les jours sans observation interrompent un épisode.">
          {episodes.error ? <ErrorState status={episodes.error.status} message={episodes.error.message} onRetry={episodes.reload} />
            : !episodes.data ? <LoadingBlock className="h-20" /> : (
              <dl className="grid grid-cols-2 gap-4 text-sm lg:grid-cols-4">
                <div><dt>Épisodes</dt><dd className="font-semibold">{formatInt(episodes.data.summary.stockout_episodes)}</dd></div>
                <div><dt>Jours cumulés</dt><dd className="font-semibold">{formatInt(episodes.data.summary.cumulative_stockout_days)}</dd></div>
                <div><dt>Durée moyenne (j)</dt><dd className="font-semibold">{formatDecimal(episodes.data.summary.avg_episode_days)}</dd></div>
                <div><dt>Durée maximale (j)</dt><dd className="font-semibold">{formatInt(episodes.data.summary.max_episode_days)}</dd></div>
              </dl>
            )}
        </Panel>
      )}
      <Panel title="Alertes prioritaires"
        subtitle={alerts.data ? `${formatInt(alerts.data.items.length)} alertes affichées sur ${formatInt(alerts.data.pagination.total_count)}` : undefined}>
        {alerts.error ? <ErrorState status={alerts.error.status} message={alerts.error.message} onRetry={alerts.reload} />
          : !alerts.data ? <LoadingBlock className="h-20" />
          : alerts.data.items.length === 0 ? <EmptyState title="Aucune alerte" description="Aucune alerte ne correspond aux filtres actifs." />
          : <ul className="space-y-3">{alerts.data.items.map((alert) => (
            <li key={`${alert.site_id}:${alert.product_id}`} className="rounded border border-line p-3 text-sm">
              <p className="font-semibold">{alert.product_id} · {siteLabel(alert.site_id)} · Priorité {alert.priority}</p>
              <p>{alert.explanation}</p>
              {alert.data_quality_warnings.length > 0 && (
                <p className="mt-1 text-xs">{alert.data_quality_warnings.map((warning) => warning.replaceAll("_", " ")).join(" · ")}</p>
              )}
            </li>
          ))}</ul>}
      </Panel>

      <div role="tabpanel" id="risk-panel" aria-labelledby={`risk-tab-${view}`}>
        {risk.error ? (
          <ErrorState status={risk.error.status} message={risk.error.message} onRetry={risk.reload} />
        ) : !risk.data ? (
          <LoadingBlock className="h-[480px]" />
        ) : risk.data.items.length === 0 ? (
          <EmptyState title="Aucun produit sur ce périmètre" description="Retirez un filtre pour élargir l'analyse." />
        ) : (
          <div aria-busy={risk.loading} className={cx("space-y-5", risk.loading && "opacity-60")}>
            {loaded < total && (
              <Notice tone="warning">
                {formatInt(loaded)} lignes affichées sur {formatInt(total)} : le classement est partiel.
              </Notice>
            )}
            <div className={cx("grid gap-5", bySite.length > 1 && "2xl:grid-cols-2")}>
              {bySite.map(([site, rows]) => (
                <SiteRanking key={site} site={site} rows={rows} kind={isStockout ? "stockout" : "overstock"} />
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function SiteRanking({ site, rows, kind }: { site: string; rows: StockRiskRow[]; kind: "stockout" | "overstock" }) {
  const [expanded, setExpanded] = useState(false);
  const isS = kind === "stockout";
  const rate = (r: StockRiskRow) => (isS ? r.stockout_rate : r.overstock_rate);
  const days = (r: StockRiskRow) => (isS ? r.stockout_days : r.overstock_days);
  const rank = (r: StockRiskRow) => (isS ? r.stockout_rank : r.overstock_rank);
  const exposed = rows.filter((r) => rate(r) > 0);
  const max = Math.max(0.0001, ...rows.map(rate));
  const visible = expanded ? rows : rows.slice(0, 10);
  const totalDays = rows.reduce((a, r) => a + days(r), 0);
  const immobilized = rows.reduce((a, r) => a + Number(r.immobilized_value_overstock), 0);
  const currency = rows[0]?.currency ?? "MAD";

  return (
    <Panel
      title={siteLabel(site)}
      subtitle={`${formatInt(rows.length)} produits classés · rang calculé pour ce site`}
      bodyClassName="p-0"
    >
      <div className="grid grid-cols-2 gap-4 border-b border-line px-5 pb-5 sm:grid-cols-3 sm:px-6">
        <Metric size="sm" label={isS ? "Produits en rupture" : "Produits en surstock"} value={`${formatInt(exposed.length)} / ${formatInt(rows.length)}`} tone={isS ? "critical" : "warning"} />
        <Metric size="sm" label={isS ? "Jours de rupture cumulés" : "Jours de surstock cumulés"} value={formatInt(totalDays)} />
        {!isS && <Metric size="sm" label="Valeur immobilisée" value={formatCurrency(immobilized, currency)} />}
        {isS && <Metric size="sm" label="Taux le plus élevé" value={formatRatePct(max)} />}
      </div>
      <div className="scroll-area overflow-x-auto">
        <table className="data-table">
          <caption className="sr-only">
            Classement {isS ? "des ruptures" : "des surstocks"} — {siteLabel(site)}
          </caption>
          <thead>
            <tr>
              <th scope="col" className="w-16">Rang site</th>
              <th scope="col">Produit</th>
              <th scope="col" className="min-w-[160px]">{isS ? "Taux de rupture" : "Taux de surstock"}</th>
              <th scope="col" className="text-right">Jours</th>
              <th scope="col" className="text-right">Disponibilité</th>
              {!isS && <th scope="col" className="text-right">Valeur immobilisée</th>}
              <th scope="col" className="text-right">Unités vendues</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr key={`${r.site_id}-${r.product_id}`}>
                <td className="num font-bold text-ink-3">#{rank(r)}</td>
                <td>
                  <span className="font-semibold text-ink">{r.product_id}</span>
                  <span className="block text-[11.5px] text-ink-3">{categoryLabel(r.category_id)}</span>
                </td>
                <td>
                  <div className="flex items-center gap-3">
                    <div className="flex-1">
                      <RatioBar value={rate(r)} max={max} tone={isS ? "critical" : "warning"} label={`${r.product_id}`} height={6} />
                    </div>
                    <span className={cx("num w-14 text-right text-[13px] font-bold", isS ? "text-critical-ink" : "text-warning-ink")}>{formatRatePct(rate(r), 1)}</span>
                  </div>
                </td>
                <td className="num text-right">
                  {formatInt(days(r))} / {formatInt(r.total_days)}
                </td>
                <td className="num text-right">{formatRatePct(r.availability_rate, 1)}</td>
                {!isS && <td className="num whitespace-nowrap text-right">{formatCurrency(r.immobilized_value_overstock, r.currency)}</td>}
                <td className="num text-right">{formatInt(r.units_sold_total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 10 && (
        <div className="border-t border-line px-5 py-3 sm:px-6">
          <Button size="sm" variant="ghost" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded}>
            {expanded ? "Afficher les 10 premiers" : `Afficher les ${formatInt(rows.length)} produits`}
          </Button>
        </div>
      )}
    </Panel>
  );
}

export default function RisksPage() {
  return (
    <Suspense fallback={<LoadingBlock className="h-[480px]" />}>
      <RiskPageInner />
    </Suspense>
  );
}
