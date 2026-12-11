/**
 * Data-source catalogue shown by the header selector.
 *
 * Authority: GET /api/v1/datasets/capabilities (server, computed from contracts/datasets/registry.json).
 * DATA_SOURCES below is only (1) French presentation text and (2) a fallback mirror shown, labelled as
 * unconfirmed, when the server catalogue cannot be read. Drift is checked by scripts/ui/check_data_sources_sync.mjs.
 * Only facts verified by full-dataset profiling are listed; no KPI is shown for a non-selectable source.
 */

export type CapabilityState = "AVAILABLE" | "PARTIAL" | "UNAVAILABLE" | "NOT TESTED";
export type CatalogueOrigin = "server" | "static";

export interface DataSource {
  identity: string;
  label: string;
  kind: "synthetic" | "real_anonymized" | "real";
  isSimulated: boolean;
  selectable: boolean;
  lifecycle: string;
  statusLabel: string;
  blocker?: string;
  license?: string;
  attribution?: string;
  units: { sales: string; money: string };
  facts?: { label: string; value: string }[];
  capabilities: Record<"A01" | "A02" | "P01" | "P02" | "D01", CapabilityState>;
}

export const DATA_SOURCES: DataSource[] = [
  {
    identity: "synthetic_demo",
    label: "Données synthétiques — Démonstration",
    kind: "synthetic",
    isSimulated: true,
    selectable: true,
    lifecycle: "ACTIVE",
    statusLabel: "Source active",
    units: { sales: "Unités simulées", money: "MAD simulés (décimaux exacts)" },
    capabilities: { A01: "AVAILABLE", A02: "AVAILABLE", P01: "AVAILABLE", P02: "AVAILABLE", D01: "AVAILABLE" },
  },
  {
    identity: "freshretailnet_lt",
    label: "FreshRetailNet-LT — Données réelles",
    kind: "real_anonymized",
    isSimulated: false,
    selectable: true,
    lifecycle: "ACTIVE_REAL_DATA_CANDIDATE",
    statusLabel: "Données réelles validées (Bronze, Silver, Gold, prévisions)",
    license: "CC BY 4.0",
    attribution: "Dingdong Inc., FreshRetailNet-LT (Hugging Face), révision dcf72462",
    units: { sales: "Ventes normalisées (coefficient éditeur inconnu)", money: "Indisponible" },
    facts: [
      { label: "Période (train)", value: "05/06/2023 → 13/07/2025" },
      { label: "Observations", value: "7 869 549 + 70 000 (éval.)" },
      { label: "Sites · villes", value: "1 057 · 18" },
      { label: "Produits · séries", value: "576 · 22 939" },
      { label: "Ruptures observées", value: "Statut horaire (1 = rupture)" },
    ],
    capabilities: { A01: "PARTIAL", A02: "PARTIAL", P01: "AVAILABLE", P02: "PARTIAL", D01: "UNAVAILABLE" },
  },
  {
    identity: "rts_mendeley",
    label: "Retail Transactions and Stocks — Données réelles",
    kind: "real",
    isSimulated: false,
    selectable: false,
    lifecycle: "DOWNLOAD_BLOCKED",
    statusLabel: "Téléchargement bloqué",
    blocker: "Téléchargement officiel refusé (HTTP 403) et aucun fichier déposé manuellement : source non profilée.",
    license: "CC BY 4.0 (indiquée par le dépôt, non vérifiée)",
    units: { sales: "Inconnue avant profilage", money: "Inconnue avant profilage" },
    capabilities: { A01: "NOT TESTED", A02: "NOT TESTED", P01: "NOT TESTED", P02: "NOT TESTED", D01: "NOT TESTED" },
  },
];

export const CAPABILITY_LABEL: Record<CapabilityState, string> = {
  AVAILABLE: "Disponible",
  PARTIAL: "Partielle",
  UNAVAILABLE: "Indisponible",
  "NOT TESTED": "Non testée",
};

export const activeDataSource = (sources: DataSource[] = DATA_SOURCES): DataSource | null =>
  sources.find((s) => s.selectable) ?? null;

export const CAPABILITIES_ENDPOINT = "/api/proxy/api/v1/datasets/capabilities";
const QUESTIONS = ["A01", "A02", "P01", "P02", "D01"] as const;
const STATES = new Set<string>(["AVAILABLE", "PARTIAL", "UNAVAILABLE", "NOT TESTED"]);
const KINDS = new Set<string>(["synthetic", "real_anonymized", "real"]);

/**
 * Validate the server catalogue and merge it with local presentation text.
 * Server fields win for everything that decides behaviour (selectable, lifecycle, capabilities, kind,
 * simulation flag). Local text is used only for French labels of identities the server also lists.
 * Returns null when the body is not a valid server catalogue (the caller then shows the fallback).
 */
export function mergeServerCatalogue(body: unknown, local: DataSource[] = DATA_SOURCES): DataSource[] | null {
  if (!body || typeof body !== "object") return null;
  const b = body as { authority?: unknown; datasets?: unknown };
  if (b.authority !== "server" || !Array.isArray(b.datasets)) return null;
  const out: DataSource[] = [];
  for (const raw of b.datasets as Record<string, unknown>[]) {
    if (!raw || typeof raw.identity !== "string" || typeof raw.selectable !== "boolean"
      || typeof raw.is_simulated !== "boolean" || typeof raw.lifecycle !== "string"
      || typeof raw.kind !== "string" || !KINDS.has(raw.kind)) return null;
    if (raw.identity === "m5") return null; // archived sources are never served
    const caps = raw.capabilities as Record<string, unknown> | undefined;
    if (!caps || !QUESTIONS.every((q) => typeof caps[q] === "string" && STATES.has(caps[q] as string))) return null;
    const known = local.find((s) => s.identity === raw.identity);
    const units = raw.units as { sales?: unknown; money?: unknown } | undefined;
    out.push({
      identity: raw.identity,
      label: known?.label ?? (typeof raw.label_fr === "string" ? raw.label_fr : raw.identity),
      kind: raw.kind as DataSource["kind"],
      isSimulated: raw.is_simulated,
      selectable: raw.selectable,
      lifecycle: raw.lifecycle,
      statusLabel: known && known.lifecycle === raw.lifecycle ? known.statusLabel : raw.selectable ? "Source active" : `Non sélectionnable (${raw.lifecycle})`,
      blocker: raw.selectable ? undefined : known?.blocker ?? (typeof raw.blocker === "string" ? raw.blocker : "Source non sélectionnable."),
      license: known?.license ?? (typeof raw.license === "string" ? raw.license : undefined),
      attribution: known?.attribution,
      units: known?.units ?? { sales: String(units?.sales ?? "Inconnue"), money: String(units?.money ?? "Inconnue") },
      facts: known && known.lifecycle === raw.lifecycle ? known.facts : undefined,
      capabilities: Object.fromEntries(QUESTIONS.map((q) => [q, caps[q] as CapabilityState])) as DataSource["capabilities"],
    });
  }
  return out;
}

export async function fetchDataSources(signal?: AbortSignal): Promise<{ sources: DataSource[]; origin: CatalogueOrigin }> {
  try {
    const res = await fetch(CAPABILITIES_ENDPOINT, { credentials: "same-origin", cache: "no-store", signal });
    if (res.ok) {
      const merged = mergeServerCatalogue(await res.json());
      if (merged) return { sources: merged, origin: "server" };
    }
  } catch {
    // fall through to the labelled fallback; never treat it as confirmed
  }
  // Fallback: never advertise a real source as usable without server confirmation.
  return { sources: conservativeFallback(), origin: "static" };
}

export function conservativeFallback(local: DataSource[] = DATA_SOURCES): DataSource[] {
  return local.map((s) =>
    s.isSimulated
      ? s
      : { ...s, selectable: false, blocker: s.blocker ?? "Disponibilité non confirmée par le serveur : aucune donnée réelle n'est affichée." }
  );
}
