import Link from "next/link";
import { EmptyState, PageHeader } from "@/components/ui/primitives";

// Replaces Next.js' default 404 view, which injects an inline <style> element that the enforced CSP (nonce-only
// <style>) rightly blocks; this page uses only the design-system stylesheet.
export default function NotFound() {
  return (
    <div>
      <PageHeader eyebrow="ERREUR 404" title="Page introuvable" description="L'adresse demandée n'existe pas ou n'est plus disponible." />
      <EmptyState
        title="Aucune page à cette adresse"
        description="Vérifiez le lien ou revenez à la vue d'ensemble pour reprendre votre navigation."
        action={
          <Link href="/" className="inline-flex min-h-9 items-center gap-1.5 whitespace-nowrap text-[13px] font-bold text-indigo-strong hover:underline">
            Revenir à la vue d&apos;ensemble
          </Link>
        }
      />
    </div>
  );
}
