import type { Metadata, Viewport } from "next";
import { Manrope } from "next/font/google";
import "./globals.css";
import { SessionProvider } from "@/components/SessionContext";
import { WorkspaceProvider } from "@/components/WorkspaceContext";
import { AppShell } from "@/components/AppShell";

// Self-hosted at build time by next/font: no runtime request to a third-party font service.
const manrope = Manrope({
  subsets: ["latin", "latin-ext"],
  weight: ["400", "500", "600", "700", "800"],
  display: "swap",
  variable: "--font-manrope",
});

export const metadata: Metadata = {
  title: "STOKORA — Intelligence des stocks",
  description:
    "STOKORA : pilotage des stocks, analyse des ventes, prévisions de demande et décisions de réapprovisionnement validées par un humain.",
  icons: { icon: "/brand/stokora-logo-transparent-fidele.png" },
};

export const viewport: Viewport = {
  themeColor: "#0b153b",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr" className={manrope.variable}>
      <body className="min-h-screen bg-canvas font-sans text-ink antialiased">
        <SessionProvider>
          <WorkspaceProvider>
            <AppShell>{children}</AppShell>
          </WorkspaceProvider>
        </SessionProvider>
      </body>
    </html>
  );
}
