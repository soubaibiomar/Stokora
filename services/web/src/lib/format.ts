/**
 * French locale formatters preserving exact KPI semantics from contracts/business_kpis.md.
 * - Fractional ratios (e.g., 0.4042 -> "+40,42 %", 0.125 -> "12,5 %") are NEVER double-multiplied.
 * - Null/unavailable KPIs display explicitly as "Indisponible", never as 0.
 */

const intFmt = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
const decFmt = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pctFmt = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 2 });

export function formatInt(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "Indisponible";
  return intFmt.format(val);
}

export function formatDecimal(val: number | string | null | undefined): string {
  if (val === null || val === undefined) return "Indisponible";
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return "Indisponible";
  return decFmt.format(num);
}

export function formatCurrency(val: string | number | null | undefined, currency = "MAD"): string {
  if (val === null || val === undefined) return "Indisponible";
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return "Indisponible";
  return `${decFmt.format(num)} ${currency}`;
}

/** Formats a fractional ratio in [0, 1] (e.g. 0.084 -> "8,4 %"). */
export function formatRatePct(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined || Number.isNaN(ratio)) return "Indisponible";
  return `${pctFmt.format(ratio * 100)} %`;
}

/**
 * Formats a fractional uplift / growth ratio (e.g. 0.4042 -> "+40,42 %", -0.05 -> "-5,0 %").
 * Per API-01 contract, comparable_uplift_pct and yoy_growth_pct are fractional ratios (1.0 = +100%).
 */
export function formatSignedUpliftRatio(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined || Number.isNaN(ratio)) return "Indisponible";
  const pct = ratio * 100;
  const sign = pct > 0 ? "+" : "";
  return `${sign}${decFmt.format(pct)} %`;
}

export function formatTurnover(val: number | null | undefined, kpiStatus?: string): string {
  if (val === null || val === undefined || Number.isNaN(val)) {
    return kpiStatus === "unavailable_zero_denominator"
      ? "Indisponible (stock nul)"
      : "Indisponible";
  }
  return `${decFmt.format(val)}×`;
}

export const SEASON_LABELS_FR: Record<string, string> = {
  winter: "Hiver",
  spring: "Printemps",
  summer: "Été",
  autumn: "Automne",
};

export const EVENT_TYPE_LABELS_FR: Record<string, string> = {
  regular: "Jours réguliers",
  holiday: "Jour férié",
  commercial_event: "Événement commercial",
  holiday_and_promo: "Jour férié + Promo",
};

export function formatSeasonFr(s: string): string {
  return SEASON_LABELS_FR[s] ?? s;
}

export function formatEventTypeFr(t: string): string {
  return EVENT_TYPE_LABELS_FR[t] ?? t;
}

export function formatIsoDateTimeFr(iso: string | null | undefined): string {
  if (!iso) return "Indisponible";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  }).format(d) + " UTC";
}

export function shortHash(h: string | null | undefined, len = 10): string {
  if (!h) return "—";
  return h.length > len ? `${h.slice(0, len)}…` : h;
}
