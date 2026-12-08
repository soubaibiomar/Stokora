"use client";

import React, { Suspense, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { AlertCircle, ArrowRight, ShieldCheck } from "lucide-react";
import { clearClientCache } from "@/lib/api-client";
import { prefersReducedMotion } from "@/components/MotionSection";

gsap.registerPlugin(useGSAP);

function LoginFormInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next") || "/";
  const expiredReason = searchParams.get("reason") === "expired";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(
    expiredReason ? "Votre session a expiré. Veuillez vous reconnecter." : null
  );

  const rootRef = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      if (!rootRef.current || prefersReducedMotion()) return;
      const tl = gsap.timeline({ defaults: { ease: "power2.out" } });
      tl.fromTo(
        "[data-login='logo']",
        { opacity: 0, y: -10, scale: 0.98 },
        { opacity: 1, y: 0, scale: 1, duration: 0.42, clearProps: "transform" }
      ).fromTo(
        "[data-login='card']",
        { opacity: 0, y: 14 },
        { opacity: 1, y: 0, duration: 0.38, clearProps: "transform" },
        "-=0.22"
      );
    },
    { scope: rootRef }
  );

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    clearClientCache();
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(data?.error?.message || "Échec de la connexion.");
        return;
      }
      const safeNext = nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/";
      router.replace(safeNext);
      router.refresh();
    } catch {
      setError("Impossible de joindre le serveur d'authentification.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      ref={rootRef}
      className="flex min-h-screen flex-col items-center justify-center bg-[var(--stokora-surface)] px-4 py-12"
    >
      <div className="w-full max-w-md">
        <div data-login="logo" className="mb-8 flex flex-col items-center text-center">
          <img
            src="/brand/stokora-logo-transparent-fidele.png"
            alt="STOKORA — Inventory Intelligence Platform"
            className="h-14 w-auto object-contain"
          />
          <p className="mt-3 text-sm text-[var(--stokora-text-muted)]">
            Plateforme analytique des stocks et de la saisonnalité des ventes
          </p>
        </div>

        <section
          data-login="card"
          aria-labelledby="login-heading"
          className="stokora-card-elevated p-6 sm:p-8"
        >
          <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-[var(--stokora-border)] bg-[var(--stokora-surface)] p-3 text-xs text-[var(--stokora-text-muted)]">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--stokora-blue)]" aria-hidden="true" />
            <p>
              <strong className="text-[var(--stokora-navy)]">Environnement de démonstration isolé :</strong>{" "}
              les sessions sont signées côté serveur (cookie <code className="font-mono">HttpOnly</code>) et
              scopées par tenant et par site. Non destiné à la production.
            </p>
          </div>

          <h1 id="login-heading" className="text-lg font-semibold text-[var(--stokora-navy)]">
            Connexion à votre espace
          </h1>

          {error ? (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-xl border border-[#F5C2C7] bg-[var(--stokora-danger-soft)] px-3.5 py-2.5 text-xs text-[#842029]"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
          ) : null}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            <div>
              <label htmlFor="username" className="block text-xs font-medium text-[var(--stokora-text)]">
                Identifiant
              </label>
              <input
                id="username"
                name="username"
                type="text"
                autoComplete="username"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="ex. analyste.sim-a"
                className="mt-1.5 block w-full rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3.5 py-2.5 text-sm text-[var(--stokora-text)] placeholder:text-[var(--stokora-text-muted)]/60 focus:border-[var(--stokora-blue)]"
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-xs font-medium text-[var(--stokora-text)]">
                Mot de passe
              </label>
              <input
                id="password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1.5 block w-full rounded-xl border border-[var(--stokora-border-strong)] bg-white px-3.5 py-2.5 text-sm text-[var(--stokora-text)] focus:border-[var(--stokora-blue)]"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[var(--stokora-navy)] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#14235B] disabled:opacity-60"
            >
              <span>{submitting ? "Vérification en cours…" : "Se connecter"}</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </form>
        </section>

        <p className="mt-6 text-center text-xs text-[var(--stokora-text-muted)]">
          STOKORA · Analytique A01 & A02 · Données synthétiques qualifiées
        </p>
      </div>
    </div>
  );
}

export default function ConnexionPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[var(--stokora-surface)] text-sm text-[var(--stokora-text-muted)]">
          Chargement…
        </div>
      }
    >
      <LoginFormInner />
    </Suspense>
  );
}
