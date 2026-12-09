"use client";

import React, { Suspense, useId, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, ArrowRight, Clock3, Eye, EyeOff, FlaskConical, LineChart, Loader2, PackageCheck, ShieldCheck } from "lucide-react";
import { clearClientCache } from "@/lib/api-client";
import { DUR, EASE, gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";

type LoginError = { kind: "invalid" | "unavailable" | "network" | "input"; message: string };

function LoginFormInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next") || "/";
  const expired = searchParams.get("reason") === "expired";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState<LoginError | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const formRef = useRef<HTMLDivElement>(null);
  const errId = useId();

  useGSAP(
    () => {
      if (prefersReducedMotion()) return;
      const tl = gsap.timeline({ defaults: { ease: EASE.out } });
      tl.fromTo("[data-login='brand-logo']", { opacity: 0, y: -8 }, { opacity: 1, y: 0, duration: DUR.route, clearProps: "transform,opacity" })
        .fromTo(
          "[data-login='headline'] > span",
          { opacity: 0, y: 22 },
          { opacity: 1, y: 0, duration: DUR.brand * 0.7, ease: EASE.emphasis, stagger: 0.09, clearProps: "transform,opacity" },
          "-=0.15"
        )
        .fromTo("[data-login='feature']", { opacity: 0, x: -10 }, { opacity: 1, x: 0, duration: DUR.route, stagger: 0.07, clearProps: "transform,opacity" }, "-=0.35")
        .fromTo("[data-login='card']", { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: DUR.route, clearProps: "transform,opacity" }, 0.12);
    },
    { scope: rootRef }
  );

  const shakeCard = () => {
    if (!formRef.current || prefersReducedMotion()) return;
    gsap.fromTo(formRef.current, { x: -6 }, { x: 0, duration: 0.42, ease: "elastic.out(1, 0.35)", clearProps: "transform" });
  };

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    if (!username.trim() || !password) {
      setError({ kind: "input", message: "Renseignez votre identifiant et votre mot de passe." });
      shakeCard();
      return;
    }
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
      if (!res.ok) {
        // Stable French messages; server internals are never echoed.
        if (res.status === 401 || res.status === 400) {
          setError({ kind: "invalid", message: "Identifiant ou mot de passe incorrect." });
        } else {
          setError({ kind: "unavailable", message: "Le service d'authentification est momentanément indisponible. Réessayez dans un instant." });
        }
        setPassword("");
        shakeCard();
        return;
      }
      setSuccess(true);
      const safeNext = nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/";
      const go = () => {
        router.replace(safeNext);
        router.refresh();
      };
      if (formRef.current && !prefersReducedMotion()) {
        gsap.to(formRef.current, { opacity: 0.6, y: -6, duration: DUR.component, ease: EASE.exit, onComplete: go });
      } else {
        go();
      }
    } catch {
      setError({ kind: "network", message: "Impossible de joindre le serveur. Vérifiez votre connexion puis réessayez." });
      shakeCard();
    } finally {
      setSubmitting(false);
    }
  }

  const invalid = error?.kind === "invalid" || error?.kind === "input";

  return (
    <div ref={rootRef} className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      {/* Brand composition */}
      <section
        aria-label="Présentation de STOKORA"
        className="relative isolate flex flex-col overflow-hidden bg-midnight px-6 py-8 text-white sm:px-10 lg:min-h-screen lg:px-14 lg:py-12"
      >
        <div aria-hidden className="brand-grid absolute inset-0 -z-10 opacity-60" />
        <div
          aria-hidden
          className="absolute -right-40 -top-40 -z-10 h-[520px] w-[520px] rounded-full opacity-50 blur-3xl"
          style={{ background: "radial-gradient(closest-side, rgba(75,59,208,0.75), transparent)" }}
        />
        <div
          aria-hidden
          className="absolute -bottom-48 -left-32 -z-10 h-[460px] w-[460px] rounded-full opacity-40 blur-3xl"
          style={{ background: "radial-gradient(closest-side, rgba(38,124,246,0.6), transparent)" }}
        />

        <div data-login="brand-logo" className="inline-flex w-fit items-center rounded-[14px] bg-white px-3 py-2 shadow-lg shadow-black/20">
          <img src="/brand/stokora-logo-transparent-fidele.png" alt="STOKORA — Inventory Intelligence Platform" className="h-10 w-auto sm:h-11" />
        </div>

        <div className="mt-10 max-w-xl lg:mt-auto">
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-sky">Intelligence des stocks</p>
          <h1 data-login="headline" className="mt-4 text-[34px] font-extrabold leading-[1.08] tracking-[-0.02em] sm:text-[44px] lg:text-[52px]">
            <span className="block">Anticipez la demande.</span>
            <span className="block bg-gradient-to-r from-[#a79bff] via-[#6aabff] to-sky bg-clip-text text-transparent">
              Maîtrisez vos stocks.
            </span>
          </h1>
          <p className="mt-5 max-w-md text-[15px] leading-relaxed text-white/70">
            Suivez ruptures et surstocks, comprenez la saisonnalité, et préparez des recommandations de réapprovisionnement
            soumises à validation humaine.
          </p>

          <ul className="mt-8 hidden space-y-3.5 sm:block">
            {[
              { icon: PackageCheck, t: "Disponibilité et immobilisation", d: "Ruptures, surstocks et valeur immobilisée par site." },
              { icon: LineChart, t: "Prévisions explicables", d: "Modèles évalués sur un test temporel figé, limites affichées." },
              { icon: ShieldCheck, t: "Décisions sous contrôle", d: "Aucune commande automatique : chaque recommandation est approuvée ou rejetée." },
            ].map(({ icon: Icon, t, d }) => (
              <li key={t} data-login="feature" className="flex gap-3.5">
                <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-white/[0.08] ring-1 ring-white/10">
                  <Icon className="h-[18px] w-[18px] text-sky" aria-hidden />
                </span>
                <span>
                  <span className="block text-sm font-semibold">{t}</span>
                  <span className="block text-[13px] text-white/60">{d}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <p className="mt-10 flex items-center gap-2 text-xs text-white/55 lg:mt-auto lg:pt-12">
          <FlaskConical className="h-3.5 w-3.5" aria-hidden />
          Démonstration isolée · toutes les données affichées sont simulées.
        </p>
      </section>

      {/* Form */}
      <main className="flex items-center justify-center px-5 py-10 sm:px-10">
        <div ref={formRef} data-login="card" className="w-full max-w-[420px]">
          <h2 className="text-[26px] font-bold tracking-[-0.01em] text-ink">Connexion</h2>
          <p className="mt-1.5 text-sm text-ink-3">Accédez à votre espace de travail STOKORA.</p>

          {expired && !error && !success ? (
            <div role="status" className="mt-6 flex items-start gap-2.5 rounded-[12px] border border-[#f0dcb5] bg-warning-soft px-3.5 py-3 text-[13px] text-warning-ink">
              <Clock3 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>Votre session a expiré. Reconnectez-vous pour reprendre là où vous en étiez.</span>
            </div>
          ) : null}

          {error ? (
            <div id={errId} role="alert" className="mt-6 flex items-start gap-2.5 rounded-[12px] border border-[#efc4cb] bg-critical-soft px-3.5 py-3 text-[13px] text-critical-ink">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{error.message}</span>
            </div>
          ) : null}

          <form onSubmit={handleSubmit} noValidate className="mt-6 space-y-5" aria-busy={submitting}>
            <div>
              <label htmlFor="username" className="block text-[13px] font-semibold text-ink-2">
                Identifiant
              </label>
              <input
                id="username"
                name="username"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                aria-invalid={invalid || undefined}
                aria-describedby={error ? errId : undefined}
                className="field mt-1.5 h-12"
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-[13px] font-semibold text-ink-2">
                Mot de passe
              </label>
              <div className="relative mt-1.5">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-invalid={invalid || undefined}
                  aria-describedby={error ? errId : undefined}
                  className="field h-12 pr-12"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-pressed={showPassword}
                  aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                  className="absolute right-1.5 top-1/2 inline-flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-ink-3 hover:bg-sunken hover:text-ink"
                >
                  {showPassword ? <EyeOff className="h-[18px] w-[18px]" aria-hidden /> : <Eye className="h-[18px] w-[18px]" aria-hidden />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting || success}
              className="inline-flex h-12 w-full items-center justify-center gap-2 rounded-[12px] bg-indigo px-4 text-[15px] font-semibold text-white shadow-[0_10px_24px_-12px_rgba(75,59,208,0.8)] transition-colors hover:bg-indigo-strong disabled:cursor-progress disabled:opacity-80"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  Vérification…
                </>
              ) : success ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  Ouverture de votre espace…
                </>
              ) : (
                <>
                  Se connecter
                  <ArrowRight className="h-4 w-4" aria-hidden />
                </>
              )}
            </button>
          </form>

          <div className="mt-8 rounded-[12px] border border-line bg-surface px-4 py-3 text-[12.5px] leading-relaxed text-ink-3">
            <p>
              <strong className="font-semibold text-ink-2">Environnement de démonstration.</strong> Session signée côté serveur
              (cookie HttpOnly), limitée à votre espace et à vos sites. Non destiné à la production.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}

export default function ConnexionPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-ink-3" aria-busy="true">
          Chargement…
        </div>
      }
    >
      <LoginFormInner />
    </Suspense>
  );
}
