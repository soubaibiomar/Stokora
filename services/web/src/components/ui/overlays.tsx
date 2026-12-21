"use client";

import React, { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { DUR, EASE, gsap, prefersReducedMotion } from "@/lib/motion";
import { cx } from "./primitives";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Shared modal behaviour: focus capture + restore, Tab trap, Escape, body scroll lock, GSAP enter animation.
 * Closing is immediate (no exit delay) so that a confirmed action is never visually postponed.
 */
export function useModal(open: boolean, onClose: () => void, panelRef: React.RefObject<HTMLDivElement | null>, backdropRef: React.RefObject<HTMLDivElement | null>, kind: "dialog" | "drawer" | "drawer-left") {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const panel = panelRef.current;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const focusFirst = () => {
      const first = panel?.querySelector<HTMLElement>("[data-autofocus]") ?? panel?.querySelector<HTMLElement>(FOCUSABLE);
      (first ?? panel)?.focus();
    };
    focusFirst();

    let tween: gsap.core.Timeline | null = null;
    if (panel && backdropRef.current && !prefersReducedMotion()) {
      tween = gsap.timeline();
      tween.fromTo(backdropRef.current, { opacity: 0 }, { opacity: 1, duration: DUR.component, ease: "power1.out" });
      if (kind === "drawer" || kind === "drawer-left") {
        tween.fromTo(panel, { xPercent: kind === "drawer" ? 100 : -100 }, { xPercent: 0, duration: DUR.route, ease: EASE.out, clearProps: "transform" }, 0);
      } else {
        tween.fromTo(panel, { opacity: 0, y: 16, scale: 0.98 }, { opacity: 1, y: 0, scale: 1, duration: DUR.component, ease: EASE.out, clearProps: "transform,opacity" }, 0.03);
      }
    }

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab" || !panel) return;
      const nodes = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((n) => n.offsetParent !== null);
      if (nodes.length === 0) {
        e.preventDefault();
        return;
      }
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      tween?.kill();
      document.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = prevOverflow;
      previouslyFocused?.focus?.();
    };
  }, [open, panelRef, backdropRef, kind]);
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  role = "dialog",
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  role?: "dialog" | "alertdialog";
  size?: "md" | "lg";
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descId = useId();
  useModal(open, onClose, panelRef, backdropRef, "dialog");
  if (!open || typeof document === "undefined") return null;
  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-end justify-center p-0 sm:items-center sm:p-6">
      <div ref={backdropRef} aria-hidden="true" onClick={onClose} className="absolute inset-0 bg-[#02060e]/72 backdrop-blur-[3px]" />
      <div
        ref={panelRef}
        role={role}
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
        className={cx(
          "relative z-[1] max-h-[92vh] w-full overflow-y-auto rounded-t-[22px] border border-line-2 bg-[#081326]/94 shadow-[var(--stk-shadow-3)] backdrop-blur-xl outline-none sm:rounded-[22px]",
          size === "lg" ? "sm:max-w-2xl" : "sm:max-w-lg"
        )}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div className="min-w-0">
            <h2 id={titleId} className="text-[17px] font-extrabold tracking-[-0.015em] text-midnight">
              {title}
            </h2>
            {description ? (
              <div id={descId} className="mt-1 text-[13px] leading-relaxed text-ink-3">
                {description}
              </div>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fermer"
            className="-mr-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-ink-3 hover:bg-sunken hover:text-ink"
          >
            <X className="h-4.5 w-4.5" aria-hidden="true" />
          </button>
        </div>
        <div className="px-6 py-5">{children}</div>
      </div>
    </div>,
    document.body
  );
}

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useModal(open, onClose, panelRef, backdropRef, "drawer");
  if (!open || typeof document === "undefined") return null;
  return createPortal(
    <div className="fixed inset-0 z-[70]">
      <div ref={backdropRef} aria-hidden="true" onClick={onClose} className="absolute inset-0 bg-[#02060e]/70 backdrop-blur-[3px]" />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="absolute inset-y-0 right-0 flex w-full max-w-[520px] flex-col border-l border-line-2 bg-[#081326]/94 shadow-[var(--stk-shadow-3)] backdrop-blur-xl outline-none"
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div className="min-w-0">
            <h2 id={titleId} className="text-[17px] font-extrabold tracking-[-0.015em] text-midnight">
              {title}
            </h2>
            {subtitle ? <div className="mt-1 text-[13px] text-ink-3">{subtitle}</div> : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fermer le panneau"
            className="-mr-2 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-ink-3 hover:bg-sunken hover:text-ink"
          >
            <X className="h-4.5 w-4.5" aria-hidden="true" />
          </button>
        </div>
        <div className="scroll-area flex-1 overflow-y-auto px-6 py-5">{children}</div>
        {footer ? <div className="border-t border-line px-6 py-4">{footer}</div> : null}
      </div>
    </div>,
    document.body
  );
}
