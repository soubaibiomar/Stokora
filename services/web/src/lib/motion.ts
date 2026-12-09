"use client";

/**
 * STOKORA motion system — single source of truth for GSAP durations, easings and helpers.
 * Principles:
 *  - Transform + opacity only (no layout-affecting properties are tweened).
 *  - Motion never delays interaction: entrances are short, interruptible and use clearProps.
 *  - prefers-reduced-motion → every helper resolves to an immediate final state (gsap.set).
 *  - Numbers are never animated through fabricated intermediate values (no count-up on KPIs).
 */
import gsap from "gsap";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(useGSAP);

export const DUR = {
  micro: 0.15,
  component: 0.24,
  route: 0.38,
  brand: 0.9,
} as const;

export const EASE = {
  out: "power3.out",
  inOut: "power2.inOut",
  emphasis: "expo.out",
  exit: "power2.in",
} as const;

export const STAGGER = {
  tight: 0.035,
  base: 0.055,
} as const;

gsap.defaults({ ease: EASE.out, duration: DUR.component });

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Staggered reveal of [data-reveal] children inside a scope. */
export function revealChildren(scope: Element, selector = "[data-reveal]", opts: { y?: number; delay?: number } = {}) {
  const targets = scope.querySelectorAll(selector);
  if (!targets.length) return null;
  if (prefersReducedMotion()) {
    gsap.set(targets, { opacity: 1, y: 0, clearProps: "transform" });
    return null;
  }
  return gsap.fromTo(
    targets,
    { opacity: 0, y: opts.y ?? 14 },
    {
      opacity: 1,
      y: 0,
      duration: DUR.route,
      ease: EASE.out,
      stagger: STAGGER.base,
      delay: opts.delay ?? 0,
      clearProps: "transform,opacity",
      overwrite: "auto",
    }
  );
}

/** Subtle "data refreshed" cue for a region after filters change: fades from 0.55 → 1 (no fake values). */
export function refreshCue(el: Element | null) {
  if (!el || prefersReducedMotion()) return;
  gsap.fromTo(el, { opacity: 0.55 }, { opacity: 1, duration: DUR.component, ease: EASE.out, overwrite: "auto" });
}

export { gsap, useGSAP };
