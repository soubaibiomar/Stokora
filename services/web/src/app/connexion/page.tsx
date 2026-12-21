"use client";

import React, { Suspense, useId, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, ArrowRight, Clock3, Eye, EyeOff, FlaskConical, Loader2, Lock, User } from "lucide-react";
import { clearClientCache } from "@/lib/api-client";
import { DUR, EASE, gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";
import { AnimatedStokoraLogo } from "@/components/brand/StokoraLogo";
import { InventoryScene } from "@/components/brand/InventoryScene";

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
  const errRef = useRef<HTMLDivElement>(null);
  const errId = useId();

  // Page choreography: left column staged around the logo reveal, then the midnight panel and its scene.
  useGSAP(
    () => {
      const root = rootRef.current;
      if (!root) return;
      root.dataset.loginState = "playing";
      const show = () => (root.dataset.loginState = "ready");
      if (prefersReducedMotion()) {
        show();
        return;
      }
      gsap.set("[data-login='stage']", { opacity: 0, y: 14 });
      gsap.set("[data-login='panel']", { opacity: 0, scale: 0.975, transformOrigin: "50% 50%" });
      gsap.set("[data-login='line']", { opacity: 0, y: 26 });
      gsap.set("[data-login='fade']", { opacity: 0, y: 10 });
      const tl = gsap.timeline({ defaults: { ease: EASE.out }, onComplete: show });
      tl.to("[data-login='panel']", { opacity: 1, scale: 1, duration: 0.7 }, 0)
        .to("[data-login='stage']", { opacity: 1, y: 0, duration: DUR.route, stagger: 0.07, clearProps: "transform,opacity" }, 0.85)
        .to("[data-login='line']", { opacity: 1, y: 0, duration: 0.6, ease: EASE.emphasis, stagger: 0.12, clearProps: "transform,opacity" }, 0.55)
        .to("[data-login='fade']", { opacity: 1, y: 0, duration: DUR.route, stagger: 0.08, clearProps: "transform,opacity" }, 1.0);
    },
    { scope: rootRef }
  );

  // Error banner entrance (opacity + translate only).
  useGSAP(
    () => {
      if (!errRef.current || prefersReducedMotion()) return;
      gsap.fromTo(errRef.current, { opacity: 0, y: -6 }, { opacity: 1, y: 0, duration: DUR.component, ease: EASE.out, clearProps: "transform,opacity" });
    },
    { dependencies: [error?.message], scope: rootRef }
  );

  const nudgeForm = () => {
    if (!formRef.current || prefersReducedMotion()) return;
    gsap.fromTo(formRef.current, { x: -7 }, { x: 0, duration: 0.36, ease: "power4.out", clearProps: "transform" });
  };

  const pulseIcon = (e: React.FocusEvent<HTMLInputElement>) => {
    const icon = e.currentTarget.parentElement?.querySelector("[data-field-icon]");
    if (icon && !prefersReducedMotion()) gsap.fromTo(icon, { scale: 0.85 }, { scale: 1, duration: DUR.micro + 0.05, ease: EASE.out, clearProps: "transform" });
  };

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    if (!username.trim() || !password) {
      setError({ kind: "input", message: "Renseignez votre identifiant et votre mot de passe." });
      nudgeForm();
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
        nudgeForm();
        return;
      }
      setSuccess(true);
      const safeNext = nextPath.startsWith("/") && !nextPath.startsWith("//") ? nextPath : "/";
      const go = () => {
        router.replace(safeNext);
        router.refresh();
      };
      if (rootRef.current && !prefersReducedMotion()) {
        const tl = gsap.timeline({ onComplete: go, defaults: { ease: EASE.exit } });
        tl.to("[data-login='panel']", { opacity: 0, x: 28, duration: 0.3 }, 0).to(formRef.current, { opacity: 0, y: -10, duration: 0.26 }, 0);
      } else {
        go();
      }
    } catch {
      setError({ kind: "network", message: "Impossible de joindre le serveur. Vérifiez votre connexion puis réessayez." });
      nudgeForm();
    } finally {
      setSubmitting(false);
    }
  }

  const invalid = error?.kind === "invalid" || error?.kind === "input";

  return (
    <div ref={rootRef} data-login-state="playing" className="app-backdrop grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.04fr)] lg:p-3">
      {/* Left — frosted glass authentication panel */}
      <main className="relative flex flex-col items-center justify-center px-6 py-10 sm:px-10 lg:py-8">
        <div ref={formRef} className="panel w-full max-w-[440px] p-7 sm:p-9">
          <div className="flex justify-center">
            <AnimatedStokoraLogo surface="dark" width="min(320px, 76vw)" delay={0.1} />
          </div>

          <div className="mt-10 text-center">
            <h1 data-login="stage" className="text-[28px] font-extrabold leading-tight tracking-[-0.01em] text-midnight">
              Connexion à votre espace
            </h1>
            <p data-login="stage" className="mt-2 text-[14px] text-ink-3">
              Accédez au pilotage de vos stocks et de vos décisions.
            </p>
          </div>

          {expired && !error && !success ? (
            <div role="status" className="mt-6 flex items-start gap-2.5 rounded-[14px] border border-amber-400/35 bg-warning-soft px-3.5 py-3 text-[13px] text-warning-ink">
              <Clock3 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>Votre session a expiré. Reconnectez-vous pour reprendre là où vous en étiez.</span>
            </div>
          ) : null}

          {error ? (
            <div ref={errRef} id={errId} role="alert" className="mt-6 flex items-start gap-2.5 rounded-[14px] border border-rose-400/35 bg-critical-soft px-3.5 py-3 text-[13px] text-critical-ink">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{error.message}</span>
            </div>
          ) : null}

          <form onSubmit={handleSubmit} noValidate className="mt-7 space-y-5" aria-busy={submitting}>
            <div data-login="stage">
              <label htmlFor="username" className="block text-[13px] font-semibold text-ink-2">
                Identifiant
              </label>
              <div className="relative mt-1.5">
                <User data-field-icon className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-ink-4" aria-hidden />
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
                  onFocus={pulseIcon}
                  aria-invalid={invalid || undefined}
                  aria-describedby={error ? errId : undefined}
                  className="field h-[52px] pl-11 text-[14px]"
                />
              </div>
            </div>

            <div data-login="stage">
              <label htmlFor="password" className="block text-[13px] font-semibold text-ink-2">
                Mot de passe
              </label>
              <div className="relative mt-1.5">
                <Lock data-field-icon className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-ink-4" aria-hidden />
                <input
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onFocus={pulseIcon}
                  aria-invalid={invalid || undefined}
                  aria-describedby={error ? errId : undefined}
                  className="field h-[52px] pl-11 pr-12 text-[14px]"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-pressed={showPassword}
                  aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
                  className="absolute right-1.5 top-1/2 inline-flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-xl text-ink-3 hover:bg-lavender hover:text-indigo-strong"
                >
                  {showPassword ? <EyeOff className="h-[18px] w-[18px]" aria-hidden /> : <Eye className="h-[18px] w-[18px]" aria-hidden />}
                </button>
              </div>
            </div>

            <button
              data-login="stage"
              type="submit"
              disabled={submitting || success}
              className="inline-flex h-[52px] w-full items-center justify-center gap-2 rounded-[14px] bg-indigo px-4 text-[15px] font-bold text-white shadow-[0_14px_28px_-14px_rgba(96,53,231,0.85)] transition-[background-color,box-shadow,transform] duration-150 hover:bg-indigo-strong active:scale-[0.99] disabled:cursor-progress disabled:opacity-80"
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

          <p data-login="stage" className="mt-7 flex items-start gap-2 rounded-[14px] bg-lavender-2 px-3.5 py-3 text-[12.5px] leading-relaxed text-ink-3">
            <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-indigo" aria-hidden />
            <span>
              <strong className="font-semibold text-ink-2">Démonstration isolée.</strong> Toutes les données affichées sont simulées.
            </span>
          </p>
        </div>
      </main>

      {/* Right — midnight glass composition */}
      <section
        data-login="panel"
        aria-label="Présentation de STOKORA"
        className="panel relative isolate order-last flex min-h-[560px] flex-col overflow-hidden rounded-[28px] px-7 pb-8 pt-10 text-white sm:px-12 lg:min-h-[calc(100vh-24px)] lg:pt-14"
      >
        <div aria-hidden className="scene-stars absolute inset-0 -z-10 opacity-80" />
        <div
          aria-hidden
          className="absolute inset-0 -z-10"
          style={{
            background:
              "radial-gradient(900px 520px at 78% 78%, rgba(96,53,231,0.5), transparent 62%), radial-gradient(640px 420px at 12% 6%, rgba(47,128,245,0.18), transparent 60%), linear-gradient(180deg, #0c0f26 0%, #151047 100%)",
          }}
        />

        <div className="mx-auto w-full max-w-[560px] text-center">
          <p data-login="fade" className="text-[12px] font-bold uppercase tracking-[0.2em] text-[#b9a6ff]">
            Intelligence des stocks
          </p>
          <h2 className="mt-4 text-[32px] font-extrabold leading-[1.12] tracking-[-0.012em] [word-spacing:0.06em] sm:text-[40px] xl:text-[46px]">
            <span data-login="line" className="block">
              Anticipez la demande.
            </span>
            <span data-login="line" className="block bg-gradient-to-r from-[#c9b8ff] via-[#9db8ff] to-[#6cc4ff] bg-clip-text text-transparent">
              Maîtrisez vos stocks.
            </span>
          </h2>
          <p data-login="fade" className="mx-auto mt-5 max-w-[470px] text-[14.5px] leading-relaxed text-white/68">
            Analysez vos performances, anticipez les besoins et optimisez vos décisions de réapprovisionnement.
          </p>
        </div>

        <InventoryScene className="pointer-events-none relative mx-auto mt-2 min-h-[300px] w-full max-w-[640px] flex-1" delay={0.9} />

        <p data-login="fade" className="mx-auto flex w-fit items-center gap-2 rounded-full bg-white/[0.07] px-3.5 py-1.5 text-[12px] text-white/70 ring-1 ring-white/10">
          <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-[#6cc4ff]" />
          Aucune commande automatique : chaque recommandation est validée par un humain.
        </p>
      </section>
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
