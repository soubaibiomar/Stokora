"use client";

import React, { useEffect, useId, useLayoutEffect, useRef } from "react";
import { AlertCircle, ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Info, RefreshCw, ShieldAlert, TriangleAlert } from "lucide-react";
import type { Tone } from "@/lib/labels";
import { DUR, EASE, gsap, prefersReducedMotion } from "@/lib/motion";
import { formatInt } from "@/lib/format";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/* ------------------------------------------------------------------ Buttons */

type ButtonVariant = "primary" | "secondary" | "ghost" | "success" | "danger" | "dark";
const BTN: Record<ButtonVariant, string> = {
  primary: "bg-indigo text-white hover:bg-[#493ad8] shadow-[0_10px_22px_-12px_rgba(91,76,240,0.85)]",
  dark: "bg-[#0c1a33] text-white border border-line-2 hover:bg-[#132647]",
  secondary: "bg-surface-2 text-ink border border-line-2 hover:border-cyan-300/40 hover:bg-lavender-2",
  ghost: "text-ink-2 hover:bg-lavender",
  success: "bg-healthy text-white hover:bg-[#0d9668]",
  danger: "bg-critical-soft text-critical-ink border border-rose-400/35 hover:bg-rose-500/25",
};

export function Button({
  variant = "secondary",
  size = "md",
  className,
  children,
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: "sm" | "md" | "lg" }) {
  return (
    <button
      type="button"
      {...rest}
      className={cx(
        "inline-flex select-none items-center justify-center gap-2 rounded-[12px] font-semibold transition-[background-color,border-color,color,box-shadow,transform] duration-150 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50",
        size === "sm" && "h-9 px-3.5 text-xs",
        size === "md" && "h-11 px-4.5 text-[13px]",
        size === "lg" && "h-12 px-6 text-sm",
        BTN[variant],
        className
      )}
    >
      {children}
    </button>
  );
}

/* ------------------------------------------------------------------ Page header */

export function PageHeader({
  eyebrow,
  title,
  description,
  code,
  actions,
}: {
  eyebrow: string;
  title: string;
  description?: React.ReactNode;
  code?: string;
  actions?: React.ReactNode;
}) {
  return (
    <header data-reveal className="relative flex flex-col gap-5 xl:flex-row xl:items-end xl:justify-between">
      <svg aria-hidden="true" viewBox="0 0 520 160" className="pointer-events-none absolute -right-6 -top-10 -z-10 hidden h-[190px] w-[560px] opacity-80 lg:block" fill="none">
        <path d="M0 150 C 120 40, 260 140, 520 20" stroke="#a78bfa" strokeOpacity="0.28" strokeWidth="1.5" />
        <path d="M40 160 C 160 70, 300 150, 520 60" stroke="#6035e7" strokeOpacity="0.14" strokeWidth="1.5" />
        <circle cx="470" cy="46" r="34" stroke="#a78bfa" strokeOpacity="0.22" strokeWidth="1.5" />
        <circle cx="470" cy="46" r="12" fill="#a78bfa" fillOpacity="0.18" />
      </svg>
      <div className="min-w-0 max-w-3xl xl:flex-1">
        <div className="flex items-center gap-2.5">
          <span className="eyebrow text-indigo">{eyebrow}</span>
          {/* Internal requirement codes (A01…D01) are intentionally not shown: they live in reports and the audit trail. */}
        </div>
        <h1 className="mt-2 text-[30px] font-extrabold leading-[1.08] tracking-[-0.03em] text-midnight sm:text-[38px]">
          {title}
        </h1>
        {description ? <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-ink-3">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-end gap-3 xl:shrink-0 xl:flex-nowrap">{actions}</div> : null}
    </header>
  );
}

/* ------------------------------------------------------------------ Panel */

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className,
  bodyClassName,
  as: As = "section",
  id,
  tone,
}: {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  as?: "section" | "div" | "article";
  id?: string;
  tone?: "default" | "dark";
}) {
  const headingId = useId();
  const dark = tone === "dark";
  return (
    <As
      data-reveal
      id={id}
      aria-labelledby={title ? headingId : undefined}
      className={cx(
        dark ? "rounded-[22px] border border-cyan-300/20 bg-[#071224]/88 text-white shadow-[var(--stk-shadow-2)] backdrop-blur-xl" : "panel",
        "min-w-0",
        className
      )}
    >
      {title || actions ? (
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-5 sm:px-7 sm:pt-6">
          <div className="min-w-0">
            {title ? (
              <h2 id={headingId} className={cx("text-[16px] font-bold tracking-[-0.015em]", dark ? "text-white" : "text-midnight")}>
                {title}
              </h2>
            ) : null}
            {subtitle ? (
              <p className={cx("mt-1 text-[13px] leading-snug", dark ? "text-white/65" : "text-ink-3")}>{subtitle}</p>
            ) : null}
          </div>
          {actions ? <div className="flex min-w-0 max-w-full shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
        </div>
      ) : null}
      <div className={cx(title || actions ? "px-5 pb-5 pt-4 sm:px-7 sm:pb-6" : "p-5 sm:p-7", bodyClassName)}>{children}</div>
    </As>
  );
}

/* ------------------------------------------------------------------ Status pill */

const PILL: Record<Tone, string> = {
  healthy: "bg-healthy-soft text-healthy-ink",
  warning: "bg-warning-soft text-warning-ink",
  critical: "bg-critical-soft text-critical-ink",
  neutral: "bg-sunken text-ink-2",
  brand: "bg-lavender text-indigo-strong",
  info: "bg-cyan-500/15 text-cyan-200",
};
const DOT: Record<Tone, string> = {
  healthy: "bg-healthy",
  warning: "bg-warning",
  critical: "bg-critical",
  neutral: "bg-ink-4",
  brand: "bg-indigo",
  info: "bg-blue",
};

export function StatusPill({ tone = "neutral", children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[11.5px] font-semibold leading-none",
        PILL[tone],
        className
      )}
    >
      <span aria-hidden="true" className={cx("h-1.5 w-1.5 rounded-full", DOT[tone])} />
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ Metrics */

export function Metric({
  label,
  value,
  unit,
  caption,
  tone,
  size = "md",
  className,
  icon,
}: {
  label: string;
  value: string;
  unit?: string;
  caption?: React.ReactNode;
  tone?: Tone;
  size?: "xl" | "lg" | "md" | "sm";
  className?: string;
  icon?: React.ReactNode;
}) {
  const valueCls =
    size === "xl"
      ? "text-[34px] sm:text-[42px] leading-[1] font-extrabold tracking-[-0.035em] [overflow-wrap:anywhere]"
      : size === "lg"
        ? "text-[32px] leading-none font-extrabold tracking-[-0.03em]"
        : size === "md"
          ? "text-[24px] leading-none font-bold tracking-[-0.02em]"
          : "text-[18px] leading-none font-bold tracking-[-0.015em]";
  return (
    <div className={cx("min-w-0", className)}>
      <p className="flex items-center gap-2 text-[12.5px] font-semibold text-ink-3">
        {tone ? <span aria-hidden="true" className={cx("h-2 w-2 shrink-0 rounded-full", DOT[tone])} /> : null}
        {icon}
        <span className="truncate">{label}</span>
      </p>
      <p className={cx("num mt-2.5 text-midnight", valueCls)}>
        {value}
        {unit ? <span className="ml-1.5 text-[0.42em] font-bold tracking-normal text-ink-3">{unit}</span> : null}
      </p>
      {caption ? <p className="mt-2 text-[12.5px] leading-snug text-ink-3">{caption}</p> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ Filters */

export function FilterSelect({
  label,
  value,
  onChange,
  options,
  allLabel,
  className,
  hideLabel,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: Array<{ value: string; label: string }>;
  allLabel?: string;
  className?: string;
  hideLabel?: boolean;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className={cx("flex min-w-0 flex-col gap-1.5", className)}>
      <label htmlFor={id} className={cx("text-[11.5px] font-semibold text-ink-3", hideLabel && "sr-only")}>
        {label}
      </label>
      <select
        id={id}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="field field-select w-full min-w-[168px]"
      >
        {allLabel !== undefined ? <option value="">{allLabel}</option> : null}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Active filter chips with individual reset — only rendered when at least one filter is active. */
export function ActiveFilters({
  items,
  onClearAll,
}: {
  items: Array<{ key: string; label: string; onClear: () => void }>;
  onClearAll?: () => void;
}) {
  if (items.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Filtres actifs">
      <span className="text-[12px] font-semibold text-ink-3">Filtres actifs</span>
      {items.map((it) => (
        <button
          key={it.key}
          type="button"
          onClick={it.onClear}
          className="inline-flex h-7 items-center gap-1.5 rounded-full bg-lavender px-3 text-[12px] font-semibold text-indigo-strong transition-colors hover:bg-cyan-400/25"
          aria-label={`Retirer le filtre ${it.label}`}
        >
          {it.label}
          <span aria-hidden="true" className="text-[14px] leading-none">×</span>
        </button>
      ))}
      {onClearAll && items.length > 1 ? (
        <button type="button" onClick={onClearAll} className="h-7 px-2 text-[12px] font-semibold text-ink-3 underline-offset-2 hover:text-ink hover:underline">
          Tout effacer
        </button>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ Segmented control (GSAP indicator) */

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  size = "md",
  idPrefix,
  fill = false,
}: {
  options: Array<{ value: T; label: React.ReactNode; tone?: Tone }>;
  value: T;
  onChange: (v: T) => void;
  ariaLabel: string;
  size?: "sm" | "md";
  idPrefix?: string;
  /** Span the container width, tabs sized to their labels: for narrow columns where the inline pill would overflow. */
  fill?: boolean;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const indRef = useRef<HTMLSpanElement>(null);
  const first = useRef(true);

  useLayoutEffect(() => {
    const wrap = wrapRef.current;
    const ind = indRef.current;
    if (!wrap || !ind) return;
    const btn = wrap.querySelector<HTMLButtonElement>(`[data-value="${CSS.escape(value)}"]`);
    if (!btn) return;
    const target = fill
      ? { x: btn.offsetLeft, y: btn.offsetTop, width: btn.offsetWidth, height: btn.offsetHeight }
      : { x: btn.offsetLeft, width: btn.offsetWidth };
    if (first.current || prefersReducedMotion()) {
      gsap.set(ind, target);
      first.current = false;
    } else {
      gsap.to(ind, { ...target, duration: DUR.component, ease: EASE.out, overwrite: "auto" });
    }
  }, [value, options.length]);

  // Tab widths follow the container in fill mode: keep the indicator on the active tab when the layout resizes.
  useEffect(() => {
    const wrap = wrapRef.current;
    const ind = indRef.current;
    if (!fill || !wrap || !ind || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      const btn = wrap.querySelector<HTMLButtonElement>('[aria-selected="true"]');
      if (btn) gsap.set(ind, { x: btn.offsetLeft, y: btn.offsetTop, width: btn.offsetWidth, height: btn.offsetHeight });
    });
    ro.observe(wrap);
    return () => ro.disconnect();
  }, [fill]);

  const onKey = (e: React.KeyboardEvent) => {
    const idx = options.findIndex((o) => o.value === value);
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const next = options[(idx + (e.key === "ArrowRight" ? 1 : options.length - 1)) % options.length];
      onChange(next.value);
      wrapRef.current?.querySelector<HTMLButtonElement>(`[data-value="${CSS.escape(next.value)}"]`)?.focus();
    }
  };

  return (
    <div
      ref={wrapRef}
      role="tablist"
      aria-label={ariaLabel}
      onKeyDown={onKey}
      className={cx(
        "relative max-w-full bg-sunken p-1",
        // fill: 2 x 2 grid on narrow screens (four labels cannot fit one row at 360 px), one row from sm up.
        fill
          ? cx("grid w-full grid-cols-2 gap-1 rounded-[20px] sm:flex sm:gap-0 sm:rounded-full", size === "sm" ? "sm:h-10" : "sm:h-12")
          : cx("inline-flex overflow-x-auto rounded-full [scrollbar-width:none]", size === "sm" ? "h-10" : "h-12")
      )}
    >
      <span
        ref={indRef}
        aria-hidden="true"
        className={cx(
          "absolute left-0 rounded-full border border-cyan-300/25 bg-[#0e2240] shadow-[0_2px_10px_-2px_rgba(34,211,238,0.28)]",
          fill ? "top-0" : "top-1 bottom-1"
        )}
        style={{ width: 0 }}
      />
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="tab"
            id={idPrefix ? `${idPrefix}-tab-${o.value}` : undefined}
            aria-controls={idPrefix ? `${idPrefix}-panel` : undefined}
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            data-value={o.value}
            onClick={() => onChange(o.value)}
            className={cx(
              "relative z-[1] inline-flex items-center gap-2 whitespace-nowrap rounded-full font-semibold transition-colors duration-150",
              fill && "h-8 justify-center sm:h-auto sm:flex-auto",
              size === "sm" ? (fill ? "px-2 text-[12.5px]" : "px-3.5 text-[12.5px]") : "px-5 text-[13px]",
              active ? "text-indigo-strong" : "text-ink-3 hover:text-ink"
            )}
          >
            {o.tone ? <span aria-hidden="true" className={cx("h-2 w-2 rounded-full", DOT[o.tone])} /> : null}
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ Tables */

export function SortHeader<K extends string>({
  label,
  sortKey,
  current,
  dir,
  onSort,
  align = "left",
}: {
  label: string;
  sortKey: K;
  current: K | null;
  dir: "asc" | "desc";
  onSort: (k: K) => void;
  align?: "left" | "right";
}) {
  const active = current === sortKey;
  const Icon = !active ? ArrowUpDown : dir === "asc" ? ArrowUp : ArrowDown;
  return (
    <th scope="col" aria-sort={active ? (dir === "asc" ? "ascending" : "descending") : "none"} className={align === "right" ? "text-right" : undefined}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={cx(
          "inline-flex items-center gap-1 uppercase tracking-[0.06em] transition-colors hover:text-ink",
          active ? "text-indigo-strong" : "",
          align === "right" && "flex-row-reverse"
        )}
      >
        {label}
        <Icon aria-hidden="true" className={cx("h-3 w-3", active ? "opacity-100" : "opacity-50")} />
      </button>
    </th>
  );
}

export function Pagination({
  offset,
  limit,
  total,
  onChange,
  noun = "lignes",
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
  noun?: string;
}) {
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.max(1, Math.ceil(total / limit));
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <nav aria-label="Pagination" className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3 sm:px-6">
      <p className="num text-[12.5px] text-ink-3">
        <span className="font-semibold text-ink">
          {formatInt(from)}–{formatInt(to)}
        </span>{" "}
        sur {formatInt(total)} {noun}
      </p>
      <div className="flex items-center gap-1.5">
        <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))} aria-label="Page précédente">
          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="hidden sm:inline">Précédent</span>
        </Button>
        <span className="num px-2 text-[12.5px] font-semibold text-ink-2" aria-live="polite">
          {page} / {pages}
        </span>
        <Button size="sm" variant="secondary" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)} aria-label="Page suivante">
          <span className="hidden sm:inline">Suivant</span>
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
      </div>
    </nav>
  );
}

/* ------------------------------------------------------------------ Notices / states */

export function Notice({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: "info" | "warning" | "brand";
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}) {
  const style =
    tone === "warning"
      ? "border-amber-400/30 bg-warning-soft text-amber-200"
      : tone === "brand"
        ? "border-cyan-300/25 bg-lavender text-cyan-100"
        : "border-cyan-300/20 bg-lavender-2 text-ink-2";
  const Icon = tone === "warning" ? TriangleAlert : Info;
  return (
    <div role="note" className={cx("flex items-start gap-3 rounded-[16px] border px-4 py-3 text-[13px] leading-relaxed", style, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        {title ? <p className="font-bold">{title}</p> : null}
        {children ? <div className={title ? "mt-0.5" : undefined}>{children}</div> : null}
      </div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cx("animate-pulse rounded-[10px] bg-sunken", className)} />;
}

export function LoadingBlock({ label = "Chargement des données", className }: { label?: string; className?: string }) {
  return (
    <div aria-busy="true" aria-live="polite" className={cx("panel space-y-4 p-6", className)}>
      <span className="sr-only">{label}…</span>
      <Skeleton className="h-4 w-40" />
      <Skeleton className="h-9 w-56" />
      <Skeleton className="h-40 w-full" />
    </div>
  );
}

export function ErrorState({ status, message, onRetry }: { status?: number; message: string; onRetry?: () => void }) {
  const isAuth = status === 401 || status === 403;
  const Icon = isAuth ? ShieldAlert : AlertCircle;
  const title =
    status === 503
      ? "Service analytique momentanément indisponible"
      : status === 504
        ? "Le serveur a mis trop de temps à répondre"
        : status === 403
          ? "Accès refusé pour ce périmètre"
          : status === 401
            ? "Session expirée"
            : status === 409
              ? "L'état a changé entre-temps"
              : "Impossible de charger ces données";
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-[14px] border border-rose-400/35 bg-critical-soft p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 h-5 w-5 shrink-0 text-critical" aria-hidden="true" />
        <div>
          <p className="text-[13.5px] font-bold text-critical-ink">{title}</p>
          <p className="mt-0.5 text-[12.5px] text-rose-200/90">{message}</p>
        </div>
      </div>
      {onRetry ? (
        <Button size="sm" variant="danger" onClick={onRetry} className="self-start sm:self-center">
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Réessayer
        </Button>
      ) : null}
    </div>
  );
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[16px] border border-dashed border-line-2 px-6 py-12 text-center">
      <span className="flex h-11 w-11 items-center justify-center rounded-full bg-lavender text-indigo">
        <Info className="h-5 w-5" aria-hidden="true" />
      </span>
      <h3 className="mt-3 text-[14px] font-bold text-midnight">{title}</h3>
      <p className="mt-1 max-w-md text-[13px] text-ink-3">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ Bars (budget / ratio) */

export function RatioBar({
  value,
  max = 100,
  tone = "brand",
  label,
  height = 8,
}: {
  value: number;
  max?: number;
  tone?: Tone;
  label: string;
  height?: number;
}) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const fill =
    tone === "critical" ? "bg-critical" : tone === "warning" ? "bg-warning" : tone === "healthy" ? "bg-healthy" : tone === "info" ? "bg-blue" : "bg-indigo";
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={Number(value.toFixed(2))}
      className="w-full overflow-hidden rounded-full bg-sunken"
      style={{ height }}
    >
      <div data-bar-fill className={cx("h-full origin-left rounded-full", fill)} style={{ width: `${pct}%` }} />
    </div>
  );
}

/* ------------------------------------------------------------------ Key / value */

export function KeyValue({ items, columns = 2 }: { items: Array<{ k: string; v: React.ReactNode; mono?: boolean }>; columns?: 1 | 2 | 3 }) {
  return (
    <dl className={cx("grid gap-x-6 gap-y-3", columns === 1 ? "grid-cols-1" : columns === 3 ? "grid-cols-1 sm:grid-cols-3" : "grid-cols-1 sm:grid-cols-2")}>
      {items.map((it) => (
        <div key={it.k} className="min-w-0">
          <dt className="text-[11.5px] font-semibold text-ink-3">{it.k}</dt>
          <dd className={cx("mt-0.5 break-words text-[13px] font-semibold text-ink", it.mono && "font-mono text-[12px] font-medium")}>{it.v}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ KPI card (approved dashboard direction) */

export function KpiCard({
  label,
  value,
  unit,
  caption,
  icon,
  tone = "brand",
  className,
  featured = false,
  children,
}: {
  label: string;
  value: string;
  unit?: string;
  caption?: React.ReactNode;
  icon: React.ReactNode;
  tone?: Tone;
  className?: string;
  /** Subtle violet/blue/lavender diffusion for the card the page wants to emphasise. */
  featured?: boolean;
  children?: React.ReactNode;
}) {
  const ICON: Record<Tone, string> = {
    healthy: "bg-healthy-soft text-healthy-ink",
    warning: "bg-warning-soft text-warning-ink",
    critical: "bg-critical-soft text-critical-ink",
    neutral: "bg-sunken text-ink-2",
    brand: "bg-lavender text-indigo-strong",
    info: "bg-cyan-500/15 text-cyan-200",
  };
  return (
    <div data-reveal className={cx("panel min-w-0 p-5 sm:p-6", featured && "diffuse", className)}>
      <div className="flex items-center gap-3.5">
        <span aria-hidden="true" className={cx("flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl", ICON[tone])}>
          {icon}
        </span>
        <p className="min-w-0 text-[13.5px] font-semibold leading-snug text-ink-3">{label}</p>
      </div>
      <p className="num mt-5 text-[34px] font-extrabold leading-none tracking-[-0.035em] text-midnight sm:text-[38px]">
        {value}
        {unit ? <span className="ml-1.5 text-[0.4em] font-bold tracking-normal text-ink-3">{unit}</span> : null}
      </p>
      {caption ? <p className="mt-3 text-[12.5px] leading-snug text-ink-3">{caption}</p> : null}
      {children}
    </div>
  );
}
