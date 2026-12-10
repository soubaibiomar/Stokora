/**
 * Data-source catalogue shown by the header selector.
 *
 * Mirror of contracts/datasets/registry.json (public view, M5 excluded). `selectable` is derived from
 * gate evidence on the server side of the contract and is checked by scripts/ui/check_data_sources_sync.mjs.
 * Only facts verified by full-dataset profiling are listed; no KPI is shown for a non-selectable source.
 */

export type CapabilityState = "AVAILABLE" | "PARTIAL" | "UNAVAILABLE" | "NOT TESTED";

export interface DataSource {
  identity: "synthetic_demo" | "freshretailnet_lt" | "rts_mendeley";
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
    selectable: false,
    lifecycle: "PROFILED",
    statusLabel: "Profilée — ingestion bloquée",
    blocker:
      "Le runtime Spark/API (0 critique, 24 élevées) n'est autorisé que pour des données synthétiques. Aucune donnée réelle n'est chargée dans l'application.",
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
    capabilities: { A01: "PARTIAL", A02: "PARTIAL", P01: "PARTIAL", P02: "PARTIAL", D01: "UNAVAILABLE" },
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

export const activeDataSource = (): DataSource => DATA_SOURCES.find((s) => s.selectable) as DataSource;
