"use client";

import React, { useState } from "react";
import { Notice } from "@/components/ui/primitives";
import { fetchCsvExport, truncationWarning } from "@/lib/export";

/** Download link of a CSV export that tells the user when the file is truncated or refused. */
export function ExportLink({ href, children }: { href: string; children: React.ReactNode }) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ title: string; text: string } | null>(null);

  const onClick = async (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setNotice(null);
    try {
      const file = await fetchCsvExport(href);
      const url = URL.createObjectURL(file.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = file.filename;
      a.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      const warning = truncationWarning(file);
      if (warning) setNotice({ title: "Export tronqué", text: warning });
    } catch (err) {
      setNotice({ title: "Export impossible", text: err instanceof Error ? err.message : "Service indisponible." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <a className="inline-flex h-10 items-center rounded border border-line px-4 text-sm" href={href} onClick={onClick} aria-busy={busy}>
        {children}
      </a>
      <div role="status" className={notice ? "order-last w-0 min-w-full" : "sr-only"}>
        {notice && <Notice tone="warning" title={notice.title}>{notice.text}</Notice>}
      </div>
    </>
  );
}
