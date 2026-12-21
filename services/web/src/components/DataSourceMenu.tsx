"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, Database, FlaskConical, Lock } from "lucide-react";
import { CAPABILITY_LABEL, activeDataSource, conservativeFallback, fetchDataSources, type CatalogueOrigin, type DataSource } from "@/lib/data-sources";
import { cx } from "./ui/primitives";
import { DUR, EASE, STAGGER, gsap, prefersReducedMotion } from "@/lib/motion";

/**
 * Header data-source selector. Only sources whose ingestion, publication and runtime-security gates
 * passed are selectable; the others are listed with their exact blocker. Nothing is fetched here.
 */
export function DataSourceMenu() {
  const [open, setOpen] = useState(false);
  const [catalogue, setCatalogue] = useState<{ sources: DataSource[]; origin: CatalogueOrigin | "loading" }>({ sources: conservativeFallback(), origin: "loading" });
  const sources = catalogue.sources;
  const active = activeDataSource(sources);

  useEffect(() => {
    const controller = new AbortController();
    fetchDataSources(controller.signal).then((next) => {
      if (!controller.signal.aborted) setCatalogue(next);
    });
    return () => controller.abort();
  }, []);
  const ref = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const btnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        btnRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    if (panelRef.current && !prefersReducedMotion()) {
      gsap.fromTo(panelRef.current, { opacity: 0, y: -6 }, { opacity: 1, y: 0, duration: DUR.component, ease: EASE.out, clearProps: "transform,opacity" });
      gsap.fromTo(panelRef.current.querySelectorAll("[data-source-item]"), { opacity: 0 }, { opacity: 1, duration: DUR.component, stagger: STAGGER.tight, clearProps: "opacity" });
    }
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        ref={btnRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls="data-source-menu"
        aria-label={`Source de données : ${active?.label ?? "aucune source active"} — afficher les sources`}
        title="Toutes les données affichées sont simulées (démonstration isolée)"
        className="inline-flex items-center gap-1.5 rounded-full bg-lavender px-3 py-1.5 text-[11.5px] font-bold text-indigo-strong hover:bg-lavender-2"
      >
        <FlaskConical className="h-3.5 w-3.5" aria-hidden />
        {!active ? (
          <>Aucune source active</>
        ) : active.isSimulated ? (
          <><span className="hidden sm:inline">Données </span>synthétiques</>
        ) : (
          <>{active.label}</>
        )}
      </button>
      {open && (
        <div
          ref={panelRef}
          id="data-source-menu"
          role="dialog"
          aria-label="Sources de données"
          className="fixed inset-x-3 top-[76px] z-50 flex max-h-[calc(100dvh-180px)] flex-col overflow-hidden rounded-[18px] border border-line-2 bg-[#081326]/95 backdrop-blur-xl shadow-[var(--stk-shadow-3)] sm:absolute sm:inset-x-auto sm:right-0 sm:top-[calc(100%+10px)] sm:max-h-[75vh] sm:w-[400px]"
        >
          <div className="border-b border-line bg-lavender-2 px-4 py-3">
            <p className="text-sm font-bold text-midnight">Sources de données</p>
            <p className="mt-0.5 text-xs text-ink-3">Seules les sources ayant franchi les contrôles d’ingestion, de publication et de sécurité sont sélectionnables.</p>
            <p className="mt-1 text-[11px] text-ink-3" data-catalogue-origin={catalogue.origin}>
              {catalogue.origin === "server"
                ? "Disponibilité confirmée par le serveur."
                : catalogue.origin === "loading"
                  ? "Vérification de la disponibilité auprès du serveur…"
                  : "Catalogue local : disponibilité non confirmée par le serveur."}
            </p>
          </div>
          <ul className="min-h-0 flex-1 divide-y divide-line overflow-y-auto overscroll-contain">
            {sources.map((s) => (
              <SourceItem key={s.identity} source={s} active={s.identity === active?.identity} confirmed={catalogue.origin === "server"} />
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function SourceItem({ source, active, confirmed }: { source: DataSource; active: boolean; confirmed: boolean }) {
  const Icon = source.isSimulated ? FlaskConical : Database;
  return (
    <li data-source-item className={cx("px-4 py-3", !source.selectable && "bg-[#060f1e]/60")} aria-disabled={!source.selectable}>
      <div className="flex items-start gap-3">
        <span aria-hidden className={cx("mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg", source.selectable ? "bg-lavender text-indigo-strong" : "bg-lavender-2 text-ink-3")}>
          <Icon className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 text-[13px] font-bold text-midnight">
            {source.label}
            {active && <Check className="h-3.5 w-3.5 text-indigo-strong" aria-label="source active" />}
            {!source.selectable && <Lock className="h-3.5 w-3.5 text-ink-3" aria-label="non sélectionnable" />}
          </p>
          <p className="text-[11.5px] font-semibold text-ink-2">{source.statusLabel}</p>
          {source.blocker && <p className="mt-1 text-[11.5px] leading-snug text-ink-3">{source.blocker}</p>}
          {source.facts && (
            <dl className="mt-2 grid grid-cols-1 gap-x-3 gap-y-1 min-[420px]:grid-cols-2">
              {source.facts.map((f) => (
                <div key={f.label} className="min-w-0">
                  <dt className="text-[10.5px] font-semibold uppercase tracking-[0.05em] text-ink-3">{f.label}</dt>
                  <dd className="text-[12px] leading-snug text-ink-2">{f.value}</dd>
                </div>
              ))}
            </dl>
          )}
          <p className="mt-2 text-[11px] text-ink-3">
            Ventes : <span className="text-ink-2">{source.units.sales}</span> · Montants : <span className="text-ink-2">{source.units.money}</span>
          </p>
          <p className="mt-1 flex flex-wrap gap-1">
            {(Object.keys(source.capabilities) as (keyof DataSource["capabilities"])[]).map((q) => (
              <span key={q} className="rounded-md border border-line px-1.5 py-0.5 text-[10.5px] text-ink-2" title={`${q} : ${CAPABILITY_LABEL[source.capabilities[q]]}`}>
                {q} · {CAPABILITY_LABEL[source.capabilities[q]]}
              </span>
            ))}
          </p>
          {source.attribution && (
            <p className="mt-1 text-[10.5px] text-ink-3">
              {source.attribution} — licence {source.license}
            </p>
          )}
          {confirmed && source.selectable && !source.isSimulated && (
            <Link
              href="/donnees-reelles"
              data-real-data-link
              className="mt-2 inline-flex items-center rounded-lg border border-line px-2.5 py-1 text-[12px] font-semibold text-indigo-strong hover:bg-lavender focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo"
            >
              Consulter les données réelles validées
            </Link>
          )}
        </div>
      </div>
    </li>
  );
}
