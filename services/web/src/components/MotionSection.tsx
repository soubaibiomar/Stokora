"use client";

import React, { useRef } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(useGSAP);

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

interface MotionSectionProps {
  children: React.ReactNode;
  className?: string;
  staggerSelector?: string;
  triggerKey?: string;
}

export function MotionSection({
  children,
  className = "",
  staggerSelector = "[data-animate='item']",
  triggerKey,
}: MotionSectionProps) {
  const ref = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      if (!ref.current || prefersReducedMotion()) return;
      const targets = ref.current.querySelectorAll(staggerSelector);
      if (targets.length === 0) {
        gsap.fromTo(
          ref.current,
          { opacity: 0, y: 12 },
          { opacity: 1, y: 0, duration: 0.36, ease: "power2.out", clearProps: "transform" }
        );
        return;
      }
      gsap.fromTo(
        targets,
        { opacity: 0, y: 12 },
        {
          opacity: 1,
          y: 0,
          duration: 0.36,
          stagger: 0.045,
          ease: "power2.out",
          clearProps: "transform",
        }
      );
    },
    { scope: ref, dependencies: [triggerKey] }
  );

  return (
    <div ref={ref} className={className}>
      {children}
    </div>
  );
}
