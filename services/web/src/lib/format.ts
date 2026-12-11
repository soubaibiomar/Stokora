/**
 * French (fr-FR) formatters preserving exact KPI semantics from contracts/business_kpis.md.
 * - Fractional ratios (0.4042 → "40,42 %") are never double-multiplied.
 * - Null / unavailable KPIs render as "Indisponible", never as 0.
 * - Monetary strings from the API are exact decimals: they are formatted, never re-computed in float
 *   for anything other than display.
 */

const LOCALE = "fr-FR";
/** fr-FR groups digits with U+202F, which several UI fonts lack; normalise to U+00A0 so thousands separators always render. */
const nf = (o: Intl.NumberFormatOptions) => {
  const inner = new Intl.NumberFormat(LOCALE, o);
  return { format: (n: number) => inner.format(n).replace(/ /g, " ") };
};
const intFmt = nf({ maximumFractionDigits: 0 });
const dec2Fmt = nf({ minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dec1Fmt = nf({ minimumFractionDigits: 1, maximumFractionDigits: 1 });
const dec4Fmt = nf({ minimumFractionDigits: 4, maximumFractionDigits: 4 });
const compactFmt = nf({ notation: "compact", maximumFractionDigits: 1 });

export const UNAVAILABLE = "Indisponible";

function toNum(val: number | string | null | undefined): number | null {
  if (val === null || val === undefined || val === "") return null;
  const n = typeof val === "string" ? Number(val) : val;
  return Number.isFinite(n) ? n : null;
}

export function formatInt(val: number | null | undefined): string {
  const n = toNum(val);
  return n === null ? UNAVAILABLE : intFmt.format(n);
}

export function formatDecimal(val: number | string | null | undefined, digits: 1 | 2 | 4 = 2): string {
  const n = toNum(val);
  if (n === null) return UNAVAILABLE;
  return (digits === 1 ? dec1Fmt : digits === 4 ? dec4Fmt : dec2Fmt).format(n);
}

export function formatCompact(val: number | null | undefined): string {
  const n = toNum(val);
  return n === null ? UNAVAILABLE : compactFmt.format(n);
}

/** Exact decimal string (e.g. "63751.67") → "63 751,67". */
export function formatMoneyAmount(val: string | number | null | undefined): string {
  const n = toNum(val);
  return n === null ? UNAVAILABLE : dec2Fmt.format(n);
}

export function formatCurrency(val: string | number | null | undefined, currency = "MAD"): string {
  const n = toNum(val);
  return n === null ? UNAVAILABLE : `${dec2Fmt.format(n)} ${currency}`;
}

/** Integer minor units (centimes) → "1 234,50 MAD" without floating-point accumulation. */
export function formatMinor(minor: number | null | undefined, currency = "MAD"): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return UNAVAILABLE;
  const neg = minor < 0;
  const abs = Math.abs(Math.trunc(minor));
  const units = Math.floor(abs / 100);
  const cents = String(abs % 100).padStart(2, "0");
  return `${neg ? "-" : ""}${intFmt.format(units)},${cents} ${currency}`;
}

/** Fractional ratio in [0, 1] → "8,40 %". */
export function formatRatePct(ratio: number | null | undefined, digits: 1 | 2 = 2): string {
  const n = toNum(ratio);
  if (n === null) return UNAVAILABLE;
  return `${(digits === 1 ? dec1Fmt : dec2Fmt).format(n * 100)} %`;
}

/** Signed fractional ratio (0.4042 → "+40,42 %"). */
export function formatSignedRatio(ratio: number | null | undefined): string {
  const n = toNum(ratio);
  if (n === null) return UNAVAILABLE;
  const pct = n * 100;
  const sign = pct > 0 ? "+" : pct < 0 ? "−" : "";
  return `${sign}${dec2Fmt.format(Math.abs(pct))} %`;
}

export function formatUnits(val: number | null | undefined, digits: 0 | 1 | 2 = 0): string {
  const n = toNum(val);
  if (n === null) return UNAVAILABLE;
  const s = digits === 0 ? intFmt.format(n) : digits === 1 ? dec1Fmt.format(n) : dec2Fmt.format(n);
  return `${s} ${Math.abs(n) >= 2 || digits > 0 ? "unités" : "unité"}`;
}

export function formatTurnover(val: number | null | undefined, kpiStatus?: string): string {
  const n = toNum(val);
  if (n === null) {
    return kpiStatus === "unavailable_zero_denominator" ? "Indisponible (stock nul)" : UNAVAILABLE;
  }
  return `${dec2Fmt.format(n)}×`;
}

const MONTHS_SHORT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
const MONTHS_LONG = [
  "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre",
];

/** "2025-03" → "mars 2025" (long) / "mars 25" (short). */
export function formatMonth(ym: string | null | undefined, style: "short" | "long" = "long"): string {
  if (!ym) return "—";
  const m = /^(\d{4})-(\d{2})$/.exec(ym);
  if (!m) return ym;
  const idx = Number(m[2]) - 1;
  return style === "short" ? `${MONTHS_SHORT[idx]} ${m[1].slice(2)}` : `${MONTHS_LONG[idx]} ${m[1]}`;
}

/** "2025-12-25" → "25 déc. 2025" — business dates are calendar dates, never shifted by timezone. */
export function formatBusinessDate(d: string | null | undefined, withYear = true): string {
  if (!d) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  if (!m) return d;
  return `${Number(m[3])} ${MONTHS_SHORT[Number(m[2]) - 1]}${withYear ? ` ${m[1]}` : ""}`;
}

const WEEKDAYS = ["dim.", "lun.", "mar.", "mer.", "jeu.", "ven.", "sam."];
export function formatWeekday(d: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  if (!m) return "";
  const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return WEEKDAYS[dt.getUTCDay()];
}

export function formatIsoDateTimeFr(iso: string | null | undefined): string {
  if (!iso) return UNAVAILABLE;
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(iso);
  const d = new Date(hasZone ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(d) + " UTC"
  );
}

export function shortHash(h: string | null | undefined, len = 10): string {
  if (!h) return "—";
  return h.length > len ? `${h.slice(0, len)}…` : h;
}

/** Percent of a/b for presentation (budget utilisation), bounded to [0, 100]. */
export function boundedPct(a: number, b: number): number {
  if (!Number.isFinite(a) || !Number.isFinite(b) || b <= 0) return 0;
  return Math.max(0, Math.min(100, (a / b) * 100));
}
