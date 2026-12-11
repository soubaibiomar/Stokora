"use client";

import React, { useRef } from "react";
import { gsap, prefersReducedMotion, useGSAP } from "@/lib/motion";

/**
 * Original isometric inventory scene for the authentication page (pure SVG + GSAP — no 3D framework,
 * no external asset). Stacked cartons with three ascending analytical bars rising from the largest one.
 * Purely decorative (aria-hidden): carries no data and never blocks interaction.
 */

const S = 46; // pixels per grid unit
const COS = 0.866;
const OX = 330;
const OY = 330;

function p(i: number, j: number, z: number): string {
  const x = OX + (i - j) * COS * S;
  const y = OY + (i + j) * 0.5 * S - z * S;
  return `${x.toFixed(1)},${y.toFixed(1)}`;
}

interface Faces {
  top: string;
  left: string;
  right: string;
  depth: number;
}

function box(i: number, j: number, z: number, w: number, d: number, h: number): Faces {
  return {
    top: [p(i, j, z + h), p(i + w, j, z + h), p(i + w, j + d, z + h), p(i, j + d, z + h)].join(" "),
    right: [p(i + w, j, z), p(i + w, j + d, z), p(i + w, j + d, z + h), p(i + w, j, z + h)].join(" "),
    left: [p(i, j + d, z), p(i + w, j + d, z), p(i + w, j + d, z + h), p(i, j + d, z + h)].join(" "),
    depth: i + j + w + d + z * 0.2,
  };
}

type Tone = "violet" | "blue" | "lilac";

function Cube({ f, tone, tape = false, id }: { f: Faces; tone: Tone; tape?: boolean; id: string }) {
  return (
    <g data-part={id}>
      <polygon points={f.left} fill={`url(#${tone}-left)`} />
      <polygon points={f.right} fill={`url(#${tone}-right)`} />
      <polygon points={f.top} fill={`url(#${tone}-top)`} />
      <polyline points={`${f.top} ${f.top.split(" ")[0]}`} fill="none" stroke="rgba(255,255,255,0.38)" strokeWidth={1} strokeLinejoin="round" />
      {tape ? <polygon points={f.top} fill="rgba(255,255,255,0.09)" /> : null}
    </g>
  );
}

export function InventoryScene({ className, delay = 0.35 }: { className?: string; delay?: number }) {
  const root = useRef<HTMLDivElement>(null);

  // Scene geometry (grid units). Largest carton carries the ascending bars.
  const big = box(-1.5, -1.5, 0, 3, 3, 2.1);
  const mid = box(-4.1, 0.6, 0, 2.2, 2.2, 1.5);
  const small = box(2.2, -2.6, 0, 1.8, 1.8, 1.1);
  const floatA = box(-3.4, -3.2, 3.4, 1.15, 1.15, 0.85);
  const floatB = box(2.9, 1.7, 2.6, 0.95, 0.95, 0.7);
  const bars = [
    box(-0.9, 0.35, 2.1, 0.62, 0.62, 1.15),
    box(-0.05, -0.15, 2.1, 0.62, 0.62, 2.0),
    box(0.8, -0.65, 2.1, 0.62, 0.62, 3.05),
  ];

  useGSAP(
    () => {
      const el = root.current;
      if (!el) return;
      if (prefersReducedMotion()) {
        el.dataset.sceneState = "static";
        return;
      }
      const cubes = gsap.utils.toArray<SVGGElement>("[data-obj]", el);
      const barEls = gsap.utils.toArray<SVGGElement>("[data-bar]", el);
      gsap.set(cubes, { opacity: 0, y: -40 });
      gsap.set(barEls, { opacity: 0, scaleY: 0, transformOrigin: "50% 100%" });
      gsap.set("[data-glow]", { opacity: 0, scale: 0.8, transformOrigin: "50% 50%" });
      el.dataset.sceneState = "playing";
      const tl = gsap.timeline({ delay, defaults: { ease: "power3.out" } });
      tl.to("[data-glow]", { opacity: 1, scale: 1, duration: 0.9 }, 0)
        .to(cubes, { opacity: 1, y: 0, duration: 0.7, stagger: 0.12 }, 0.05)
        .to(barEls, { opacity: 1, scaleY: 1, duration: 0.55, stagger: 0.14 }, 0.6)
        .add(() => {
          el.dataset.sceneState = "idle";
          // Gentle, low-amplitude drift (transform only). Stops under reduced motion via the guard above.
          cubes.forEach((c, i) => {
            gsap.to(c, { y: i % 2 === 0 ? -7 : 6, duration: 3.4 + i * 0.45, ease: "sine.inOut", repeat: -1, yoyo: true, delay: i * 0.2 });
          });
        });
    },
    { scope: root }
  );

  const ordered = [
    { f: mid, tone: "lilac" as Tone, id: "mid", tape: true },
    { f: small, tone: "violet" as Tone, id: "small", tape: true },
    { f: big, tone: "violet" as Tone, id: "big", tape: true },
  ].sort((a, b) => a.f.depth - b.f.depth);

  return (
    <div ref={root} aria-hidden="true" className={className} data-scene-state="pending">
      <svg viewBox="0 0 660 620" className="absolute inset-0 h-full w-full" role="presentation" focusable="false" overflow="visible">
        <defs>
          {(
            [
              ["violet", "#a78bfa", "#6035e7", "#3b1fa8", "#7c58f5", "#4b25c8"],
              ["lilac", "#c7b8ff", "#8a67f2", "#5a3bd0", "#9d82f6", "#6a47de"],
              ["blue", "#9fd4ff", "#2f80f5", "#1a55c7", "#4a97ff", "#2468e0"],
            ] as const
          ).map(([name, topA, , , rightA, leftA]) => (
            <React.Fragment key={name}>
              <linearGradient id={`${name}-top`} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor={topA} />
                <stop offset="1" stopColor={name === "blue" ? "#4a97ff" : "#8f6cff"} />
              </linearGradient>
              <linearGradient id={`${name}-right`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={rightA} />
                <stop offset="1" stopColor={name === "blue" ? "#1a55c7" : "#3a1fa8"} />
              </linearGradient>
              <linearGradient id={`${name}-left`} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor={leftA} />
                <stop offset="1" stopColor={name === "blue" ? "#12379a" : "#241470"} />
              </linearGradient>
            </React.Fragment>
          ))}
          <radialGradient id="floor-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0" stopColor="#7c58f5" stopOpacity="0.55" />
            <stop offset="0.55" stopColor="#4b25c8" stopOpacity="0.22" />
            <stop offset="1" stopColor="#4b25c8" stopOpacity="0" />
          </radialGradient>
        </defs>

        <ellipse data-glow cx={OX} cy={OY + 96} rx={300} ry={128} fill="url(#floor-glow)" style={{ transformBox: "fill-box" }} />
        <ellipse cx={OX} cy={OY + 112} rx={190} ry={46} fill="#0a0d24" opacity="0.28" />

        {ordered.map((o) => (
          <g key={o.id} data-obj={o.id}>
            <Cube f={o.f} tone={o.tone} id={o.id} tape={o.tape} />
            {o.id === "big" ? (
              <g>
                {bars.map((b, idx) => (
                  <g key={idx} data-bar={idx} style={{ transformBox: "fill-box" }}>
                    <Cube f={b} tone="blue" id={`bar-${idx}`} />
                  </g>
                ))}
              </g>
            ) : null}
          </g>
        ))}

        <g data-obj="floatA">
          <Cube f={floatA} tone="lilac" id="floatA" />
        </g>
        <g data-obj="floatB">
          <Cube f={floatB} tone="violet" id="floatB" />
        </g>
      </svg>
    </div>
  );
}
