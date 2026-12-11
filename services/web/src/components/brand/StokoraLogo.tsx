"use client";

import React, { useRef } from "react";
import { gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";

/**
 * STOKORA logo — true-alpha assets derived from the approved logo (public/brand/stokora-original-fond-blanc.png).
 *
 *  - <StokoraLogo />          stable single transparent image (sidebar, headers, mobile).
 *  - <AnimatedStokoraLogo />  native GSAP reveal built from independently positioned transparent layers:
 *        0.00–0.34 s  inventory box rises into place (shown alone first)
 *        0.22–0.82 s  three ascending bars grow bottom → top, staggered, saturating as they rise
 *        0.70–1.30 s  wordmark revealed left → right with a clip-path mask, then firms to full ink
 *        1.05–1.45 s  tagline fades up while the whole composition settles
 *    Total 1.5 s, no loop, no bounce. prefers-reduced-motion shows the final logo immediately.
 *    The reveal never blocks interaction: the component is purely presentational (pointer-events: none).
 */

const ASPECT = 1137 / 380;

/** Layer boxes in % of the logo canvas — generated with the assets (public/brand/logo-layout.json). */
const L = {
  box: { x: 0.5277, y: 1.5789, w: 31.9261, h: 96.8421 },
  "bar-1": { x: 8.883, y: 24.4737, w: 4.3096, h: 22.1053 },
  "bar-2": { x: 14.0721, y: 14.2105, w: 4.4855, h: 32.1053 },
  "bar-3": { x: 19.3492, y: 1.5789, w: 4.6614, h: 45.0 },
  wordmark: { x: 35.2682, y: 27.6316, w: 64.204, h: 40.5263 },
  tagline: { x: 35.796, y: 73.9474, w: 63.6763, h: 15.2632 },
} as const;
type LayerKey = keyof typeof L;

const pos = (k: LayerKey): React.CSSProperties => ({
  left: `${L[k].x}%`,
  top: `${L[k].y}%`,
  width: `${L[k].w}%`,
  height: `${L[k].h}%`,
});

export type LogoSurface = "light" | "dark";

export function StokoraLogo({
  surface = "light",
  symbolOnly = false,
  className,
  height = 40,
}: {
  surface?: LogoSurface;
  symbolOnly?: boolean;
  className?: string;
  /** Rendered height in px; width follows the original proportions. */
  height?: number;
}) {
  const src = symbolOnly
    ? "/brand/stokora-symbol.png"
    : surface === "dark"
      ? "/brand/stokora-logo-transparent-on-dark.png"
      : "/brand/stokora-logo-transparent.png";
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src}
      alt={symbolOnly ? "STOKORA" : "STOKORA — Inventory Intelligence Platform"}
      className={className}
      style={{ height, width: "auto", display: "block" }}
      draggable={false}
    />
  );
}

export function AnimatedStokoraLogo({
  animate = true,
  surface = "light",
  className,
  width,
  delay = 0,
  onComplete,
}: {
  animate?: boolean;
  surface?: LogoSurface;
  className?: string;
  /** CSS width of the logo (e.g. 360 or "min(360px, 80vw)"). Height follows the original aspect ratio. */
  width?: number | string;
  /** Seconds before the reveal starts (lets a parent timeline stage the page first). */
  delay?: number;
  onComplete?: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const suffix = surface === "dark" ? "-on-dark" : "";
  const label = "STOKORA — Inventory Intelligence Platform";

  useGSAP(
    () => {
      const el = root.current;
      if (!el) return;
      if (!animate || prefersReducedMotion()) {
        el.style.visibility = "visible";
        el.dataset.logoState = "complete";
        onComplete?.();
        return;
      }
      const q = (k: string) => el.querySelector<HTMLElement>(`[data-layer="${k}"]`)!;
      const bars = [q("bar-1"), q("bar-2"), q("bar-3")];
      gsap.set(q("box"), { opacity: 0, y: 18, scale: 0.9, transformOrigin: "50% 100%" });
      // Each bar grows from its own base in the box opening and saturates as it rises (approved reveal reference).
      gsap.set(bars, { opacity: 0, scaleY: 0, filter: "saturate(0.55) brightness(1.12)", transformOrigin: "50% 100%" });
      gsap.set(q("wordmark"), { clipPath: "inset(0% 100% 0% 0%)", opacity: 0.55, x: -10 });
      gsap.set(q("tagline"), { opacity: 0, y: 6 });
      gsap.set(el, { scale: 0.985, transformOrigin: "50% 50%" });
      el.style.visibility = "visible";
      el.dataset.logoState = "playing";

      const tl = gsap.timeline({
        delay,
        defaults: { ease: "power3.out" },
        onComplete: () => {
          el.dataset.logoState = "complete";
          gsap.set([el, q("box"), ...bars, q("wordmark"), q("tagline")], { clearProps: "transform,opacity,clipPath,filter" });
          onComplete?.();
        },
      });
      tl.to(q("box"), { opacity: 1, y: 0, scale: 1, duration: 0.34 }, 0)
        .to(bars, { opacity: 1, scaleY: 1, duration: 0.34, ease: "power3.out", stagger: 0.13 }, 0.22)
        .to(bars, { filter: "saturate(1) brightness(1)", duration: 0.3, ease: "power1.out", stagger: 0.13 }, 0.34)
        .to(q("wordmark"), { clipPath: "inset(0% 0% 0% 0%)", x: 0, duration: 0.5, ease: "power2.inOut" }, 0.7)
        .to(q("wordmark"), { opacity: 1, duration: 0.35, ease: "power1.out" }, 0.95)
        .to(q("tagline"), { opacity: 1, y: 0, duration: 0.4 }, 1.05)
        .to(el, { scale: 1, duration: 0.4, ease: "power2.out" }, 1.05);
    },
    { scope: root, dependencies: [animate, delay] }
  );

  const layer = (k: LayerKey, file: string) => (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      key={k}
      data-layer={k}
      src={`/brand/layers/${file}.png`}
      alt=""
      aria-hidden="true"
      draggable={false}
      decoding="async"
      className="absolute block select-none"
      style={{ ...pos(k), willChange: animate ? "transform, opacity" : undefined }}
    />
  );

  return (
    <div
      ref={root}
      role="img"
      aria-label={label}
      data-logo-state={animate ? "pending" : "complete"}
      className={["pointer-events-none relative", className].filter(Boolean).join(" ")}
      style={{ width: width ?? 360, aspectRatio: String(ASPECT), visibility: animate ? "hidden" : "visible" }}
    >
      {layer("box", "box")}
      {layer("bar-1", "bar-1")}
      {layer("bar-2", "bar-2")}
      {layer("bar-3", "bar-3")}
      {layer("wordmark", `wordmark${suffix}`)}
      {layer("tagline", `tagline${suffix}`)}
    </div>
  );
}
