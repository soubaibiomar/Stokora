"use client";

import React, { useEffect, useRef } from "react";
import { ArrowRight, CheckCircle2, Clock, Database, Layers, Radio, Server, X, XCircle } from "lucide-react";
import { useModal } from "@/components/ui/overlays";

export interface LineageStage {
  id: string;
  title: string;
  tech: string;
  sourcePath: string;
  contract: string;
  status: "online" | "offline" | "historical";
  statusLabel: string;
  icon: "db" | "cdc" | "kafka" | "spark" | "delta";
}

function StageIcon({ kind }: { kind: LineageStage["icon"] }) {
  const cls = "h-4 w-4 text-indigo";
  if (kind === "db") return <Database className={cls} aria-hidden />;
  if (kind === "cdc") return <Radio className={cls} aria-hidden />;
  if (kind === "kafka") return <Server className={cls} aria-hidden />;
  if (kind === "spark") return <Clock className={cls} aria-hidden />;
  return <Layers className={cls} aria-hidden />;
}

export function LineageDrawer({
  open,
  onClose,
  stages,
  triggerRef,
}: {
  open: boolean;
  onClose: () => void;
  stages: LineageStage[];
  triggerRef: React.RefObject<HTMLButtonElement | null>;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);
  useModal(open, onClose, panelRef, backdropRef, "drawer");

  // Safari does not focus a clicked button, so the shared hook alone could not restore focus to the trigger.
  useEffect(() => {
    if (!open) return;
    const trigger = triggerRef.current;
    return () => trigger?.focus();
  }, [open, triggerRef]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-labelledby="lineage-drawer-title">
      <div
        ref={backdropRef}
        aria-hidden="true"
        onClick={onClose}
        className="absolute inset-0 bg-midnight/45"
      />
      <div
        ref={panelRef}
        tabIndex={-1}
        className="relative z-10 flex h-full w-full max-w-[460px] flex-col bg-surface text-ink shadow-[var(--stk-shadow-3)] focus:outline-none"
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-indigo-strong">Lignage streaming & Lakehouse</p>
            <h2 id="lineage-drawer-title" className="mt-1 text-lg font-bold tracking-tight text-midnight">
              PostgreSQL → Delta Gold
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-ink-3">
              Statut honnête basé sur la sonde BFF et les artefacts vérifiés. Aucune métrique de débit ou de lag n&apos;est simulée.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fermer le tiroir de lignage"
            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-line-2 bg-surface text-ink-2 transition-colors hover:bg-lavender hover:text-indigo-strong"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        {/* Focusable so that the list can be scrolled from the keyboard. */}
        <ol tabIndex={0} aria-label="Étapes du lignage" className="flex-1 space-y-3 overflow-y-auto px-6 py-5">
          {stages.map((stage, idx) => (
            <li key={stage.id} className="relative">
              <div className="rounded-2xl border border-line bg-surface-2 p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-lavender">
                      <StageIcon kind={stage.icon} />
                    </span>
                    <div>
                      <p className="text-sm font-semibold text-midnight">{stage.title}</p>
                      <p className="text-[11.5px] text-ink-3">{stage.tech}</p>
                    </div>
                  </div>
                  <span
                    className={
                      stage.status === "online"
                        ? "inline-flex items-center gap-1 rounded-full border border-[#bfe3d6] bg-healthy-soft px-2.5 py-0.5 text-[10.5px] font-semibold text-healthy-ink"
                        : stage.status === "historical"
                        ? "inline-flex items-center gap-1 rounded-full border border-line-2 bg-sunken px-2.5 py-0.5 text-[10.5px] font-semibold text-ink-2"
                        : "inline-flex items-center gap-1 rounded-full border border-[#f0dcb5] bg-warning-soft px-2.5 py-0.5 text-[10.5px] font-semibold text-warning-ink"
                    }
                  >
                    {stage.status === "online" ? (
                      <CheckCircle2 className="h-3 w-3" aria-hidden />
                    ) : stage.status === "offline" ? (
                      <XCircle className="h-3 w-3" aria-hidden />
                    ) : null}
                    {stage.statusLabel}
                  </span>
                </div>
                <p className="mt-3 text-xs leading-relaxed text-ink-3">{stage.contract}</p>
                <p className="mt-2 truncate rounded-lg border border-line bg-surface px-2.5 py-1.5 font-mono text-[11px] text-ink-2">
                  {stage.sourcePath}
                </p>
              </div>
              {idx < stages.length - 1 && (
                <div className="flex justify-center py-1 text-violet" aria-hidden="true">
                  <ArrowRight className="h-3.5 w-3.5 rotate-90" />
                </div>
              )}
            </li>
          ))}
        </ol>

        <div className="border-t border-line px-6 py-4 text-[11px] leading-relaxed text-ink-3">
          Référence d&apos;audit : <span className="font-mono text-ink">49a8a5d</span> (compliance/cdc-full). Les données M5 réelles restent en préflight lecture seule.
        </div>
      </div>
    </div>
  );
}
