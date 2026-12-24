/** CSV exports through the BFF: the file plus what the API says about it (row count, truncation). */

export interface CsvExport {
  blob: Blob;
  filename: string;
  rows: number | null;
  truncated: boolean;
}

export async function fetchCsvExport(url: string): Promise<CsvExport> {
  const res = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
    throw new Error(body?.error?.message ?? `Export indisponible (HTTP ${res.status}).`);
  }
  const rows = res.headers.get("x-stokora-rows");
  return {
    blob: await res.blob(),
    filename: /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? "stokora_export.csv",
    rows: rows !== null && /^\d+$/.test(rows) ? Number(rows) : null,
    truncated: res.headers.get("x-stokora-truncated") === "true",
  };
}

/** Warning to show with a truncated file, null when the export is complete. */
export function truncationWarning(e: Pick<CsvExport, "rows" | "truncated">): string | null {
  if (!e.truncated) return null;
  const kept = e.rows === null ? "les premières lignes" : `les ${new Intl.NumberFormat("fr-FR").format(e.rows)} premières lignes`;
  return `Le fichier contient seulement ${kept}. Affinez les filtres pour exporter le reste.`;
}
