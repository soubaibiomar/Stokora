import { NextResponse } from "next/server";
import { derivePipelineState, parseComponents, UNKNOWN_COMPONENTS } from "@/lib/telemetry";

export const dynamic = "force-dynamic";

// The API bounds its own database probe (about 2.5 s): wait longer than that, or an outage would read as a timeout.
const READY_TIMEOUT_MS = 4000;

interface ProbeResult {
  reachable: boolean;
  status: number | null;
  latencyMs: number | null;
  error: string | null;
}

async function probe(url: string, timeoutMs = 1500): Promise<{ result: ProbeResult; body: unknown }> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const t0 = Date.now();
  try {
    const res = await fetch(url, { signal: ctrl.signal, cache: "no-store" });
    const latencyMs = Date.now() - t0;
    const body: unknown = await res.json().catch(() => null);
    return {
      result: { reachable: res.ok, status: res.status, latencyMs, error: res.ok ? null : `HTTP ${res.status}` },
      body,
    };
  } catch (err) {
    const msg = err instanceof Error ? (err.name === "AbortError" ? "timeout" : err.message) : "unreachable";
    return { result: { reachable: false, status: null, latencyMs: Date.now() - t0, error: msg }, body: null };
  } finally {
    clearTimeout(timer);
  }
}

export async function GET() {
  const apiBase = (process.env.STOKORA_API_INTERNAL_URL || "").replace(/\/+$/, "");
  const checkedAt = new Date().toISOString();

  if (!apiBase) {
    return NextResponse.json({
      checkedAt,
      apiConfigured: false,
      apiLive: { reachable: false, status: null, latencyMs: null, error: "STOKORA_API_INTERNAL_URL not configured" },
      apiReady: { reachable: false, status: null, latencyMs: null, error: "STOKORA_API_INTERNAL_URL not configured" },
      components: UNKNOWN_COMPONENTS,
      pipelineState: "offline",
      projection: {
        table: "reporting.decisions_summary_d01",
        script: "pipelines/reporting/project_to_postgres.py",
        codePatched: true,
        liveRowCount: null,
        note: "Code de projection D01 corrigé (transaction ACID + conversion centimes→MAD). Comptage réel non vérifié tant que PostgreSQL/API est hors ligne.",
      },
      provenance: [
        { id: "synthetic", label: "SYNTHETIC", detail: "14/14 exigences · 9/9 scénarios (49a8a5d)", tone: "cyan" },
        { id: "frn", label: "FRN A500 TRAIN-ONLY", detail: "177 002 lignes · 85,271 s (non éval)", tone: "teal" },
        { id: "m5", label: "M5 PREFLIGHT", detail: "30 490 séries · 68,2% zéros · 87,88 s", tone: "slate" },
      ],
    });
  }

  const [{ result: apiLive }, { result: apiReady, body: readyBody }] = await Promise.all([
    probe(`${apiBase}/health/live`),
    probe(`${apiBase}/health/ready`, READY_TIMEOUT_MS),
  ]);
  const components = parseComponents(readyBody);

  return NextResponse.json({
    checkedAt,
    apiConfigured: true,
    apiLive,
    apiReady,
    components,
    pipelineState: derivePipelineState(apiLive.reachable, apiReady.reachable, components),
    projection: {
      table: "reporting.decisions_summary_d01",
      script: "pipelines/reporting/project_to_postgres.py",
      codePatched: true,
      liveRowCount: null,
      note:
        components.database === "ready"
          ? "PostgreSQL joint — rafraîchissement reporting disponible pour réconcilier les lignes D01."
          : components.database === "unreachable"
          ? "PostgreSQL hors ligne — projection D01 impossible, aucune télémétrie en direct simulée."
          : "État de PostgreSQL non confirmé par l'API — aucune télémétrie en direct simulée.",
    },
    provenance: [
      { id: "synthetic", label: "SYNTHETIC", detail: "14/14 exigences · 9/9 scénarios (49a8a5d)", tone: "cyan" },
      { id: "frn", label: "FRN A500 TRAIN-ONLY", detail: "177 002 lignes · 85,271 s (non éval)", tone: "teal" },
      { id: "m5", label: "M5 PREFLIGHT", detail: "30 490 séries · 68,2% zéros · 87,88 s", tone: "slate" },
    ],
  });
}
