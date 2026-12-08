"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Info } from "lucide-react";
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
  formatEventTypeFr,
  formatInt,
  formatSignedUpliftRatio,
} from "@/lib/format";
import type { EventSalesResponse, FilterMetadataResponse } from "@/lib/types";
import { useSession } from "@/components/SessionContext";
import { MotionSection } from "@/components/MotionSection";
import { EmptyState, ErrorBanner, ProvenanceBar, SkeletonPanel } from "@/components/StatusStates";

const PAGE_SIZE = 30;
const SITE_COLORS = ["#6B39D3", "#267CF6", "#159875", "#E99824"];

export default function SaisonnaliteEvenementsPage() {
  const { session, selectedDataset } = useSession();
  const [siteId, setSiteId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [eventType, setEventType] = useState("");
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState<FilterMetadataResponse | null>(null);
  const [data, setData] = useState<EventSalesResponse | null>(null);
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
    apiClient
      .getEvents(
        {
          dataset: selectedDataset || undefined,
          site_id: siteId || undefined,
          category_id: categoryId || undefined,
          event_type: eventType || undefined,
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
          message: err instanceof Error ? err.message : "Erreur de chargement des événements commerciaux.",
        });
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [session, selectedDataset, siteId, categoryId, eventType, offset]);

  useEffect(() => {
    return loadData();
  }, [loadData, reloadTick]);

  // Grouped comparison by event_name across sites (clearly distinguishing SIM_SITE_1 vs SIM_SITE_2!)
  const { groupedData, siteKeys } = useMemo(() => {
    const sitesSet = new Set<string>();
    const byEvent = new Map<string, Record<string, string | number>>();
    for (const r of data?.items ?? []) {
      if (r.event_type === "regular" || r.comparable_uplift_pct === null) continue;
      sitesSet.add(r.site_id);
      const evKey = `${r.event_name || formatEventTypeFr(r.event_type)} (${r.category_id})`;
      const row = byEvent.get(evKey) ?? { event: evKey };
      row[r.site_id] = Number((r.comparable_uplift_pct * 100).toFixed(2));
      byEvent.set(evKey, row);
    }
    return {
      groupedData: Array.from(byEvent.values()).slice(0, 10),
      siteKeys: Array.from(sitesSet).sort(),
    };
  }, [data]);

  const totalCount = data?.pagination.total_count ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
            A02 · Jours fériés et événements commerciaux
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[var(--stokora-navy)]">
            Saisonnalité et événements
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--stokora-text-muted)]">
            Comment évoluent les ventes en fonction des saisons, des jours fériés et des événements commerciaux ?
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
            aria-label="Filtrer par type d'événement"
            value={eventType}
            onChange={(e) => {
              setEventType(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3 py-2 text-xs font-medium text-[var(--stokora-text)]"
          >
            <option value="">Tous les types</option>
            {(filters?.event_types ?? ["regular", "holiday", "commercial_event", "holiday_and_promo"]).map((et) => (
              <option key={et} value={et}>{formatEventTypeFr(et)}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Mandatory Non-Causal Caveat Banner */}
      <div
        role="note"
        className="flex items-start gap-3 rounded-xl border border-[#D8CEFA] bg-[#F5F2FF] px-4 py-3 text-xs text-[#3C1E8A]"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[var(--stokora-violet)]" aria-hidden="true" />
        <p>
          <strong>Association observée uniquement · Calendrier simulé :</strong> les écarts comparatifs sont mesurés
          site par site par rapport à la moyenne journalière des jours réguliers de la même catégorie. Ils ne prouvent
          pas un effet causal commercial.
        </p>
      </div>

      <ProvenanceBar provenance={data} />

      {error ? (
        <ErrorBanner status={error.status} message={error.message} onRetry={() => setReloadTick((t) => t + 1)} />
      ) : null}

      {loading && !data ? (
        <SkeletonPanel heightClass="h-80" />
      ) : data && data.items.length === 0 ? (
        <EmptyState title="Aucun événement disponible" description="Aucun résultat pour ces critères." />
      ) : data ? (
        <MotionSection triggerKey={`${data.snapshot_id}-${offset}-${siteId}-${categoryId}-${eventType}`} className="space-y-6">
          {groupedData.length > 0 ? (
            <section data-animate="item" className="stokora-card p-5">
              <h2 className="text-sm font-semibold text-[var(--stokora-navy)]">
                Comparaison par site de l&apos;écart observé vs jours réguliers (%)
              </h2>
              <p className="mt-0.5 text-xs text-[var(--stokora-text-muted)]">
                Chaque barre représente un site distinct (ex. SIM_SITE_1 vs SIM_SITE_2) avec sa propre base régulière.
              </p>
              <div className="mt-4 h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={groupedData} margin={{ top: 8, right: 16, left: 0, bottom: 32 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E7F2" vertical={false} />
                    <XAxis
                      dataKey="event"
                      tick={{ fontSize: 10, fill: "#525E7A" }}
                      interval={0}
                      angle={-18}
                      textAnchor="end"
                    />
                    <YAxis unit="%" tick={{ fontSize: 11, fill: "#525E7A" }} />
                    <Tooltip formatter={(v) => [`${Number(v) > 0 ? "+" : ""}${v} %`, "Écart observé"]} />
                    <Legend />
                    {siteKeys.map((sk, idx) => (
                      <Bar
                        key={sk}
                        dataKey={sk}
                        name={sk}
                        fill={SITE_COLORS[idx % SITE_COLORS.length]}
                        radius={[6, 6, 0, 0]}
                        isAnimationActive={false}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          ) : null}

          <section data-animate="item" className="stokora-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--stokora-border)] px-5 py-3.5 text-xs">
              <span className="font-semibold text-[var(--stokora-navy)]">
                {formatInt(totalCount)} agrégats (site × catégorie × événement)
              </span>
              <span className="text-[var(--stokora-text-muted)]">
                Mention : Association observée · Calendrier simulé
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[920px] text-left text-xs">
                <thead className="bg-[var(--stokora-surface)] text-[11px] uppercase tracking-wider text-[var(--stokora-text-muted)]">
                  <tr>
                    <th className="px-4 py-3">Événement</th>
                    <th className="px-4 py-3">Type</th>
                    <th className="px-4 py-3">Site</th>
                    <th className="px-4 py-3">Catégorie</th>
                    <th className="px-4 py-3 text-right">Jours</th>
                    <th className="px-4 py-3 text-right">Moy. événement</th>
                    <th className="px-4 py-3 text-right">Base régulière</th>
                    <th className="px-4 py-3 text-right">Écart observé</th>
                    <th className="px-4 py-3 text-right">CA brut</th>
                    <th className="px-4 py-3">Qualification</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--stokora-border)]">
                  {data.items.map((r) => (
                    <tr
                      key={`${r.site_id}-${r.category_id}-${r.event_type}-${r.event_name}`}
                      className="hover:bg-[var(--stokora-surface)]/60"
                    >
                      <td className="px-4 py-3 font-medium text-[var(--stokora-navy)]">
                        {r.event_name || "Base régulière"}
                      </td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">
                        {formatEventTypeFr(r.event_type)}
                      </td>
                      <td className="px-4 py-3 font-medium text-[var(--stokora-text)]">{r.site_id}</td>
                      <td className="px-4 py-3 text-[var(--stokora-text-muted)]">{r.category_id}</td>
                      <td className="tabular-nums px-4 py-3 text-right">{r.event_days}</td>
                      <td className="tabular-nums px-4 py-3 text-right">{formatDecimal(r.avg_daily_units)} u/j</td>
                      <td className="tabular-nums px-4 py-3 text-right text-[var(--stokora-text-muted)]">
                        {r.regular_avg_daily_units !== null ? `${formatDecimal(r.regular_avg_daily_units)} u/j` : "Indisponible"}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold text-[var(--stokora-violet)]">
                        {formatSignedUpliftRatio(r.comparable_uplift_pct)}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right">
                        {formatCurrency(r.raw_revenue_total, r.currency)}
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex rounded-full bg-[#F5F2FF] px-2.5 py-0.5 text-[11px] font-medium text-[#3C1E8A]">
                          {r.association_label}
                        </span>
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
