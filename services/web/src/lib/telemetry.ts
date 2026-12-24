/** Readiness of the API components, as reported by the API itself in /health/ready. Nothing is inferred between them. */

export type SnapshotState = "ready" | "unavailable" | "unknown";
export type DatabaseState = "ready" | "unreachable" | "not_configured" | "unknown";
export type PipelineState = "ready" | "degraded" | "offline";

export interface ReadinessComponents {
  snapshot: SnapshotState;
  database: DatabaseState;
}

export const UNKNOWN_COMPONENTS: ReadinessComponents = { snapshot: "unknown", database: "unknown" };

/** Reads the components of a 200 body or of a 503 error body; anything unrecognised stays "unknown", never "ready". */
export function parseComponents(body: unknown): ReadinessComponents {
  const root = body as { components?: unknown; error?: { components?: unknown } } | null;
  const raw = (root?.components ?? root?.error?.components ?? {}) as { snapshot?: unknown; database?: unknown };
  const { snapshot, database } = raw;
  return {
    snapshot: snapshot === "ready" || snapshot === "unavailable" ? snapshot : "unknown",
    database: database === "ready" || database === "unreachable" || database === "not_configured" ? database : "unknown",
  };
}

export function derivePipelineState(apiLive: boolean, apiReady: boolean, c: ReadinessComponents): PipelineState {
  if (!apiLive && !apiReady) return "offline";
  return apiReady && c.snapshot === "ready" && c.database === "ready" ? "ready" : "degraded";
}

/** Only a confirmed connection is shown as online: an unconfigured or unverified database never gets a healthy style. */
export function describeDatabase(state: DatabaseState): { status: "online" | "offline"; label: string } {
  if (state === "ready") return { status: "online", label: "Base jointe" };
  if (state === "unreachable") return { status: "offline", label: "Base hors ligne" };
  return { status: "offline", label: state === "not_configured" ? "Base non configurée" : "État inconnu" };
}

/** D01 tile while no row count is read: says whether the projection can run, never that rows were projected. */
export function describeProjection(database: DatabaseState): string {
  return database === "ready" ? "DISPONIBLE" : database === "unreachable" ? "HORS LIGNE" : "NON VÉRIFIÉ";
}

/** Short reason shown when the pipeline is degraded. */
export function describeDegraded(c: ReadinessComponents): string {
  const reasons = [
    c.snapshot === "unavailable" ? "snapshot non prêt" : c.snapshot === "unknown" ? "snapshot non vérifié" : "",
    c.database === "ready" ? "" : `PostgreSQL ${c.database === "unreachable" ? "hors ligne" : c.database === "not_configured" ? "non configuré" : "non vérifié"}`,
  ].filter(Boolean);
  return ["API vivante", ...reasons].join(" · ");
}
