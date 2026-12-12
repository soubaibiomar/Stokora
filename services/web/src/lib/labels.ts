/**
 * Business-facing French labels for machine identifiers.
 * Rules:
 *  - Only mappings that are established by the data contract or by the owner brief are translated.
 *  - The original identifier is never discarded: every helper keeps it available for technical details.
 *  - Unknown values fall back to the raw identifier (never to an invented label).
 */

export const CATEGORY_LABELS: Record<string, string> = {
  CAT_BEV: "Boissons",
  CAT_DRY: "Produits secs",
  CAT_FRESH: "Produits frais",
  CAT_HOME: "Maison",
};

export function categoryLabel(id: string | null | undefined): string {
  if (!id) return "—";
  return CATEGORY_LABELS[id] ?? id;
}

/** Synthetic site identifiers: keep the identifier but present it in a readable way. */
export function siteLabel(id: string | null | undefined): string {
  if (!id) return "—";
  const m = /^SIM_SITE_(\d+)$/.exec(id);
  return m ? `Site simulé ${m[1]}` : id;
}

export const SEASON_LABELS: Record<string, string> = {
  winter: "Hiver",
  spring: "Printemps",
  summer: "Été",
  autumn: "Automne",
};
export const SEASON_ORDER = ["winter", "spring", "summer", "autumn"] as const;

export function seasonLabel(s: string | null | undefined): string {
  if (!s) return "—";
  return SEASON_LABELS[s] ?? s;
}

export const EVENT_TYPE_LABELS: Record<string, string> = {
  regular: "Jours réguliers",
  holiday: "Jour férié simulé",
  commercial_event: "Événement commercial",
  holiday_and_promo: "Jour férié et promotion",
};

export function eventTypeLabel(t: string | null | undefined): string {
  if (!t) return "—";
  return EVENT_TYPE_LABELS[t] ?? t;
}

/** Event names present in the synthetic calendar (simulator spec v1). */
export const EVENT_NAME_LABELS: Record<string, string> = {
  REGULAR_DAY: "Jours réguliers",
  PROMO_BACK_TO_SCHOOL: "Promotion rentrée",
  PROMO_SPRING: "Promotion de printemps",
  PROMO_WINTER_DEALS: "Bonnes affaires d'hiver",
  SIM_AUTUMN_DAY: "Journée d'automne",
  SIM_NEW_YEAR: "Nouvel an",
  SIM_SPRING_DAY: "Journée de printemps",
  SIM_SUMMER_FESTIVAL: "Festival d'été",
};

export function eventNameLabel(name: string | null | undefined): string {
  if (!name) return "—";
  if (EVENT_NAME_LABELS[name]) return EVENT_NAME_LABELS[name];
  if (name.includes("+")) return name.split("+").map((n) => EVENT_NAME_LABELS[n] ?? n).join(" + ");
  return name;
}

export const APPROVAL_STATUS: Record<string, { label: string; tone: Tone }> = {
  modified: { label: "Modifiée", tone: "healthy" },
  pending_human_approval: { label: "En attente de validation", tone: "brand" },
  approved: { label: "Approuvée", tone: "healthy" },
  rejected: { label: "Rejetée", tone: "neutral" },
  expired: { label: "Expirée", tone: "neutral" },
  superseded: { label: "Remplacée", tone: "neutral" },
};

export function approvalStatus(s: string | null | undefined): { label: string; tone: Tone } {
  if (!s) return { label: "—", tone: "neutral" };
  return APPROVAL_STATUS[s] ?? { label: s, tone: "neutral" };
}

export const SOLVER_STATUS: Record<string, { label: string; tone: Tone }> = {
  OPTIMAL: { label: "Solution optimale", tone: "healthy" },
  FEASIBLE: { label: "Solution réalisable", tone: "warning" },
  INFEASIBLE: { label: "Problème infaisable", tone: "critical" },
  TIME_LIMIT: { label: "Limite de temps atteinte", tone: "warning" },
  INVALID_INPUT: { label: "Entrée invalide", tone: "critical" },
  UNAVAILABLE: { label: "Solveur indisponible", tone: "critical" },
};

export function solverStatus(s: string | null | undefined): { label: string; tone: Tone } {
  if (!s) return { label: "—", tone: "neutral" };
  return SOLVER_STATUS[s] ?? { label: s, tone: "neutral" };
}

export const HORIZON_COMPLETENESS: Record<string, string> = {
  complete_7d: "Horizon complet",
  incomplete: "Horizon incomplet",
};

export function horizonLabel(s: string | null | undefined): string {
  if (!s) return "—";
  return HORIZON_COMPLETENESS[s] ?? s;
}

export const ELIGIBILITY: Record<string, string> = {
  eligible: "Éligible",
  ineligible: "Non éligible",
  not_eligible: "Non éligible",
};

export function eligibilityLabel(s: string | null | undefined): string {
  if (!s) return "—";
  return ELIGIBILITY[s] ?? s;
}

export const ROLE_LABELS: Record<string, string> = {
  analyst: "Analyste",
  approver: "Approbateur",
  admin: "Administrateur",
};

export function roleLabel(r: string): string {
  return ROLE_LABELS[r] ?? r;
}

export const PRIORITY_LABELS: Record<string, string> = {
  A: "A · Haute",
  B: "B · Moyenne",
  C: "C · Standard",
};

export const MODEL_LABELS: Record<string, string> = {
  mllib_gbt_regressor: "Gradient boosting (Spark MLlib)",
  p02_rf_regressor: "Forêt aléatoire — régression",
  p02_logistic_classifier: "Régression logistique — classification",
  p02_rf_classifier: "Forêt aléatoire — classification",
};

export function modelLabel(m: string | null | undefined): string {
  if (!m) return "—";
  return MODEL_LABELS[m] ?? m;
}

export type Tone = "healthy" | "warning" | "critical" | "neutral" | "brand" | "info";

/**
 * Sites a principal may filter on. An empty `sites` claim means "every site of the tenant" (server-side rule),
 * so the list then comes from the tenant's own filter metadata, never from another tenant.
 */
export function authorizedSites(sessionSites: string[] | undefined, known: string[] | undefined): string[] {
  return sessionSites && sessionSites.length > 0 ? sessionSites : known ?? [];
}

export function sitesScopeLabel(sessionSites: string[] | undefined): string {
  if (!sessionSites || sessionSites.length === 0) return "Tous les sites de l'espace";
  return sessionSites.length === 1 ? siteLabel(sessionSites[0]) : `${sessionSites.length} sites autorisés`;
}
