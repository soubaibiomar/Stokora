import type { Metadata } from "next";
import "./globals.css";
import { SessionProvider } from "@/components/SessionContext";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "STOKORA — Plateforme d'Intelligence des Stocks",
  description:
    "Application analytique sécurisée STOKORA pour le suivi des ruptures de stock, surstocks (A01) et de la saisonnalité des ventes (A02).",
  icons: {
    icon: "/brand/stokora-logo-transparent-fidele.png",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body className="min-h-screen antialiased">
        <SessionProvider>
          <AppShell>{children}</AppShell>
        </SessionProvider>
      </body>
    </html>
  );
}
