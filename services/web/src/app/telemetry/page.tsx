import type { Metadata } from "next";
import { GlassTelemetryView } from "@/components/telemetry/GlassTelemetryView";

export const metadata: Metadata = {
  title: "Télémétrie Glass UI — STOKORA",
  description: "Supervision temps réel honnête, lignage CDC vers Delta Gold et statut de projection D01.",
};

export default function TelemetryPage() {
  return <GlassTelemetryView />;
}
