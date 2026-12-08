"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { apiClient, ApiClientError, clearClientCache, setClientCacheScope } from "@/lib/api-client";
import type { SessionInfo } from "@/lib/types";

interface SessionContextValue {
  session: SessionInfo | null;
  loading: boolean;
  selectedDataset: string;
  setSelectedDataset: (ds: string) => void;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue>({
  session: null,
  loading: true,
  selectedDataset: "",
  setSelectedDataset: () => {},
  logout: async () => {},
  refreshSession: async () => {},
});

function readCookie(name: string): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : "";
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedDataset, setSelectedDataset] = useState("");
  const router = useRouter();
  const pathname = usePathname();

  const refreshSession = useCallback(async () => {
    if (pathname === "/connexion") {
      setLoading(false);
      return;
    }
    try {
      const s = await apiClient.getSession();
      setClientCacheScope(s.tenant_id, s.sub);
      setSession(s);
      setSelectedDataset((prev) => {
        if (prev && (s.datasets.length === 0 || s.datasets.includes(prev))) return prev;
        return s.datasets[0] || "";
      });
    } catch (err) {
      clearClientCache();
      setSession(null);
      if (err instanceof ApiClientError && err.status === 401 && pathname !== "/connexion") {
        router.replace(`/connexion?reason=expired&next=${encodeURIComponent(pathname)}`);
      }
    } finally {
      setLoading(false);
    }
  }, [pathname, router]);

  useEffect(() => {
    if (pathname !== "/connexion" && !session) {
      void refreshSession();
    } else if (pathname === "/connexion") {
      setLoading(false);
    }
  }, [pathname, session, refreshSession]);

  const logout = useCallback(async () => {
    try {
      const csrf = readCookie("stokora_csrf");
      await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: csrf ? { "x-stokora-csrf": csrf } : {},
      });
    } finally {
      clearClientCache();
      setSession(null);
      setSelectedDataset("");
      router.replace("/connexion");
    }
  }, [router]);

  return (
    <SessionContext.Provider
      value={{ session, loading, selectedDataset, setSelectedDataset, logout, refreshSession }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  return useContext(SessionContext);
}
