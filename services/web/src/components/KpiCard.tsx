"use client";

import React from "react";

interface KpiCardProps {
  label: string;
  value: string;
  sublabel?: string;
  tone?: "default" | "danger" | "warning" | "success" | "brand";
  prominence?: "primary" | "secondary";
}

const TONE_ACCENT: Record<NonNullable<KpiCardProps["tone"]>, string> = {
  default: "bg-[var(--stokora-border-strong)]",
  brand: "bg-[var(--stokora-violet)]",
  danger: "bg-[var(--stokora-danger)]",
  warning: "bg-[var(--stokora-warning)]",
  success: "bg-[var(--stokora-success)]",
};

const TONE_VALUE: Record<NonNullable<KpiCardProps["tone"]>, string> = {
  default: "text-[var(--stokora-text)]",
  brand: "text-[var(--stokora-navy)]",
  danger: "text-[var(--stokora-danger)]",
  warning: "text-[#B87009]",
  success: "text-[var(--stokora-success)]",
};

export function KpiCard({
  label,
  value,
  sublabel,
  tone = "default",
  prominence = "primary",
}: KpiCardProps) {
  return (
    <article
      data-animate="item"
      className={`stokora-card relative overflow-hidden ${
        prominence === "primary" ? "p-5" : "p-4"
      }`}
    >
      <span
        aria-hidden="true"
        className={`absolute left-0 top-0 h-full w-1 ${TONE_ACCENT[tone]}`}
      />
      <p className="text-xs font-medium uppercase tracking-wider text-[var(--stokora-text-muted)]">
        {label}
      </p>
      <p
        className={`tabular-nums mt-2 font-semibold tracking-tight ${
          prominence === "primary" ? "text-2xl sm:text-[1.75rem]" : "text-xl"
        } ${TONE_VALUE[tone]}`}
      >
        {value}
      </p>
      {sublabel ? (
        <p className="mt-1.5 text-xs text-[var(--stokora-text-muted)] leading-relaxed">{sublabel}</p>
      ) : null}
    </article>
  );
}
