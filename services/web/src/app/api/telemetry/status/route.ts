import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

interface ProbeResult {
  reachable: boolean;
  status: number | null;
  latencyMs: number | null;
  error: string | null;
}

async function probe(url: string, timeoutMs = 1500): Promise<ProbeResult> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const t0 = Date.now();
  try {
    const res = await fetch(url, { signal: ctrl.signal, cache: "no-store" });
    return {
      reachable: res.ok,
      status: res.status,
      latencyMs: Date.now() - t0,
      error: res.ok ? null : `HTTP ${res.status}`,
    };
  } catch (err) {
    const msg = err instanceof Error ? (err.name === "AbortError" ? "timeout" : err.message) : "unreachable";
    return { reachable: false, status: null, latencyMs: Date.now() - t0, error: msg };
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

  const [apiLive, apiReady] = await Promise.all([
    probe(`${apiBase}/health/live`),
    probe(`${apiBase}/health/ready`),
  ]);

  return NextResponse.json({
    checkedAt,
    apiConfigured: true,
    apiLive,
    apiReady,
    pipelineState: apiReady.reachable ? "ready" : apiLive.reachable ? "degraded" : "offline",
    projection: {
      table: "reporting.decisions_summary_d01",
      script: "pipelines/reporting/project_to_postgres.py",
      codePatched: true,
      liveRowCount: null,
      note: apiReady.reachable
        ? "API prête — rafraîchissement reporting disponible pour réconcilier les lignes D01."
        : "API/PostgreSQL arrêté — aucune télémétrie en direct simulée.",
    },
    provenance: [
      { id: "synthetic", label: "SYNTHETIC", detail: "14/14 exigences · 9/9 scénarios (49a8a5d)", tone: "cyan" },
      { id: "frn", label: "FRN A500 TRAIN-ONLY", detail: "177 002 lignes · 85,271 s (non éval)", tone: "teal" },
      { id: "m5", label: "M5 PREFLIGHT", detail: "30 490 séries · 68,2% zéros · 87,88 s", tone: "slate" },
    ],
  });
}
