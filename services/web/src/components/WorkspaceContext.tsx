"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { apiClient } from "@/lib/api-client";
import type { ForecastMetadataResponse, SnapshotMeta } from "@/lib/types";
import { useSession } from "./SessionContext";

interface WorkspaceValue {
  snapshot: SnapshotMeta | null;
  forecastMeta: ForecastMetadataResponse | null;
  /** Latest complete forecast origin = simulated business date of the predictive layer. */
  businessDate: string | null;
  ready: boolean;
}

const Ctx = createContext<WorkspaceValue>({ snapshot: null, forecastMeta: null, businessDate: null, ready: false });

/**
 * Loads the two pieces of workspace context shown in the shell (data freshness and simulated business date)
 * exactly once per authenticated identity + dataset. Pages reuse it instead of refetching forecast metadata.
 */
export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const { session, selectedDataset } = useSession();
  const [snapshot, setSnapshot] = useState<SnapshotMeta | null>(null);
  const [forecastMeta, setForecastMeta] = useState<ForecastMetadataResponse | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!session) {
      setSnapshot(null);
      setForecastMeta(null);
      setReady(false);
      return;
    }
    const ctrl = new AbortController();
    Promise.allSettled([
      apiClient.getCurrentSnapshot(selectedDataset || undefined, ctrl.signal),
      apiClient.getForecastMetadata(selectedDataset || undefined, ctrl.signal),
    ]).then(([s, f]) => {
      if (ctrl.signal.aborted) return;
      setSnapshot(s.status === "fulfilled" ? s.value : null);
      setForecastMeta(f.status === "fulfilled" ? f.value : null);
      setReady(true);
    });
    return () => ctrl.abort();
  }, [session, selectedDataset]);

  return (
    <Ctx.Provider
      value={{
        snapshot,
        forecastMeta,
        businessDate: forecastMeta?.latest_complete_origins?.[0] ?? null,
        ready,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useWorkspace() {
  return useContext(Ctx);
}
