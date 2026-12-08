import React from "react";
import Link from "next/link";
import { Lock } from "lucide-react";

export default function ReapprovisionnementFuturePage() {
  return (
    <section className="stokora-card mx-auto max-w-2xl p-8 text-center">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--stokora-surface-subtle)] text-[var(--stokora-navy)]">
        <Lock className="h-5 w-5" aria-hidden="true" />
      </div>
      <p className="mt-4 text-xs font-semibold uppercase tracking-wider text-[var(--stokora-violet)]">
        Module réservé · Non implémenté
      </p>
      <h1 className="mt-1 text-xl font-semibold text-[var(--stokora-navy)]">
        Optimisation du réapprovisionnement sous budget (D01)
      </h1>
      <p className="mt-2 text-sm text-[var(--stokora-text-muted)] leading-relaxed">
        Le moteur d&apos;optimisation décisionnelle sous contrainte budgétaire et le circuit d&apos;approbation humaine
        (D01) ne sont pas encore implémentés. Aucune recommandation de commande n&apos;est générée dans UI-01.
      </p>
      <div className="mt-6">
        <Link
          href="/"
          className="inline-flex items-center rounded-xl bg-[var(--stokora-navy)] px-4 py-2 text-xs font-semibold text-white hover:bg-[#14235B]"
        >
          Retour à la vue d&apos;ensemble
        </Link>
      </div>
    </section>
  );
}
