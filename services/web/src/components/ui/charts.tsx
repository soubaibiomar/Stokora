"use client";

import React, { useId, useRef, useState } from "react";
import { Table2 } from "lucide-react";
import { cx } from "./primitives";
import { DUR, gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";

/**
 * STOKORA chart kit — shared Recharts styling.
 * Rules: no smoothing (type="linear"), no invented intervals, a data-table alternative for every chart,
 * red reserved for stockouts, amber for overstock, indigo/blue for neutral demand series.
 */

export const CHART = {
  indigo: "#6366f1",
  blue: "#38bdf8",
  sky: "#67e8f9",
  violet: "#a78bfa",
  lavender: "rgba(34, 211, 238, 0.25)",
  midnight: "#e6f1f8",
  stockout: "#fb7185",
  overstock: "#f59e0b",
  healthy: "#10b981",
  grid: "rgba(148, 210, 235, 0.12)",
  axis: "#94b4d4",
  muted: "#65809d",
  series: ["#6366f1", "#38bdf8", "#a78bfa", "#10b981", "#f59e0b", "#fb7185"],
} as const;

export const axisProps = {
  tick: { fill: CHART.axis, fontSize: 11, fontFamily: "var(--font-jakarta), system-ui, sans-serif" },
  tickLine: false,
  axisLine: { stroke: CHART.grid },
} as const;

export const gridProps = { stroke: CHART.grid, strokeDasharray: "3 4", vertical: false } as const;

export interface TooltipRow {
  label: string;
  value: string;
  color?: string;
}

interface RechartsPayloadEntry {
  name?: string | number;
  value?: unknown;
  color?: string;
  dataKey?: string | number;
  payload?: Record<string, unknown>;
}

/** Tooltip renderer: callers format values themselves so units are always explicit. */
export function ChartTooltip({
  active,
  payload,
  label,
  title,
  rows,
}: {
  active?: boolean;
  payload?: RechartsPayloadEntry[];
  label?: string | number;
  title?: (label: string | number | undefined, payload: RechartsPayloadEntry[]) => React.ReactNode;
  rows: (payload: RechartsPayloadEntry[]) => TooltipRow[];
}) {
  if (!active || !payload || payload.length === 0) return null;
  const list = rows(payload);
  return (
    <div className="min-w-44 rounded-[14px] border border-line-2 bg-[#081326]/95 px-3.5 py-3 text-xs shadow-[var(--stk-shadow-3)] backdrop-blur-md">
      <p className="mb-1.5 font-semibold text-ink">{title ? title(label, payload) : String(label ?? "")}</p>
      <ul className="space-y-1">
        {list.map((r) => (
          <li key={r.label} className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-1.5 text-ink-3">
              {r.color && <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: r.color }} />}
              {r.label}
            </span>
            <span className="num font-semibold text-ink">{r.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Legend({ items }: { items: Array<{ label: string; color: string; dashed?: boolean }> }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-3">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <span
            aria-hidden
            className="inline-block h-0.5 w-4 rounded"
            style={
              i.dashed
                ? { backgroundImage: `linear-gradient(90deg, ${i.color} 55%, transparent 55%)`, backgroundSize: "6px 2px" }
                : { background: i.color, height: 8, width: 8, borderRadius: 999 }
            }
          />
          {i.label}
        </li>
      ))}
    </ul>
  );
}

/**
 * Wraps a chart with an accessible caption and a toggleable data table (the textual alternative).
 * The table is always in the DOM for assistive technology; the toggle only reveals it visually.
 */
export function ChartFrame({
  caption,
  height = 280,
  children,
  table,
  legend,
  className,
}: {
  caption: string;
  height?: number;
  children: React.ReactNode;
  table: { columns: string[]; rows: Array<Array<string>> };
  legend?: React.ReactNode;
  className?: string;
}) {
  const [showTable, setShowTable] = useState(false);
  const id = useId();
  const plot = useRef<HTMLDivElement>(null);
  // One-time left→right wipe when the chart first mounts with data (not replayed on filter refreshes).
  useGSAP(
    () => {
      if (!plot.current || prefersReducedMotion()) return;
      gsap.fromTo(
        plot.current,
        { clipPath: "inset(0% 100% 0% 0%)" },
        { clipPath: "inset(0% 0% 0% 0%)", duration: DUR.route + 0.3, ease: "power2.out", clearProps: "clipPath" }
      );
    },
    { scope: plot }
  );
  return (
    <figure className={cx("min-w-0", className)} aria-labelledby={`${id}-cap`}>
      <figcaption id={`${id}-cap`} className="sr-only">
        {caption}
      </figcaption>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">{legend}</div>
        <button
          type="button"
          onClick={() => setShowTable((v) => !v)}
          aria-expanded={showTable}
          aria-controls={`${id}-tbl`}
          className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-ink-3 hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--stk-focus)]"
        >
          <Table2 className="h-3.5 w-3.5" aria-hidden />
          {showTable ? "Afficher le graphique" : "Voir les données"}
        </button>
      </div>
      <div ref={plot} aria-hidden={showTable} className={cx(showTable && "hidden")} style={{ height }}>
        {children}
      </div>
      <div id={`${id}-tbl`} className={cx(showTable ? "scroll-area max-h-[360px] overflow-auto" : "sr-only")}>
        <table className="data-table">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              {table.columns.map((c, i) => (
                <th key={c} scope="col" className={i > 0 ? "text-right" : undefined}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((r, ri) => (
              <tr key={ri}>
                {r.map((cell, ci) =>
                  ci === 0 ? (
                    <th key={ci} scope="row" className="font-medium">
                      {cell}
                    </th>
                  ) : (
                    <td key={ci} className="num text-right">
                      {cell}
                    </td>
                  )
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}

/** Adapter so pages can pass a typed row formatter as Recharts `content`. */
export function tooltipContent(
  rows: (payload: RechartsPayloadEntry[]) => TooltipRow[],
  title?: (label: string | number | undefined, payload: RechartsPayloadEntry[]) => React.ReactNode
) {
  function TooltipContent(props: unknown) {
    const p = props as { active?: boolean; payload?: RechartsPayloadEntry[]; label?: string | number };
    return <ChartTooltip active={p.active} payload={p.payload} label={p.label} rows={rows} title={title} />;
  }
  return TooltipContent;
}

export type { RechartsPayloadEntry };
