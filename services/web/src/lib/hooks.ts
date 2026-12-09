"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ApiClientError } from "./api-client";
import { DUR, EASE, STAGGER, gsap, prefersReducedMotion, useGSAP } from "./motion";

export interface ApiState<T> {
  data: T | null;
  error: { status?: number; message: string } | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Fetches real API data with abort-on-change. Previous data stays visible while a refetch runs
 * (no flash to empty), and an expired session (401) sends the user to the login page with a reason.
 * `enabled=false` keeps the hook idle (e.g. waiting for a dependency).
 */
export function useApi<T>(fetcher: (signal: AbortSignal) => Promise<T>, deps: unknown[], enabled = true): ApiState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiState<T>["error"]>(null);
  const [loading, setLoading] = useState<boolean>(enabled);
  const [nonce, setNonce] = useState(0);
  const router = useRouter();
  const pathname = usePathname();
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    fetcherRef
      .current(ctrl.signal)
      .then((d) => {
        if (!ctrl.signal.aborted) setData(d);
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        if (e instanceof DOMException && e.name === "AbortError") return;
        if (e instanceof ApiClientError) {
          if (e.status === 401) {
            router.replace(`/connexion?reason=expired&next=${encodeURIComponent(pathname)}`);
            return;
          }
          setError({ status: e.status, message: e.message });
        } else {
          setError({ message: e instanceof Error ? e.message : "Erreur inattendue" });
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { data, error, loading, reload };
}

/**
 * Page entrance choreography: reveals [data-reveal] blocks once, when the page's primary data is ready.
 * Elements already revealed are tagged so later filter changes don't replay the entrance.
 */
export function usePageReveal(ready: boolean) {
  const scope = useRef<HTMLDivElement>(null);
  useGSAP(
    () => {
      const el = scope.current;
      if (!el) return;
      const fresh = Array.from(el.querySelectorAll<HTMLElement>("[data-reveal]:not([data-revealed])"));
      fresh.forEach((n) => n.setAttribute("data-revealed", ""));
      if (!fresh.length) return;
      if (prefersReducedMotion()) {
        gsap.set(fresh, { opacity: 1 });
        return;
      }
      gsap.fromTo(
        fresh,
        { opacity: 0, y: 12 },
        { opacity: 1, y: 0, duration: DUR.route, ease: EASE.out, stagger: STAGGER.base, clearProps: "transform,opacity", overwrite: "auto" }
      );
    },
    { dependencies: [ready], scope }
  );
  return scope;
}
