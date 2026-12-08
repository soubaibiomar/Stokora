# STOKORA — UI Design System & Motion Specification (`UI-01`)

**Scope:** First user-facing Next.js + TypeScript + GSAP Business Intelligence application for **A01** (ruptures de stock et surstocks) and **A02** (saisonnalité, jours fériés et événements commerciaux).  
**Implementation:** `services/web/` (`stokora-web:ui01-s1`)

---

## 1. Brand Assets & Visual References Audit

### Approved Local Assets Used Verbatim
- **Primary Logo:** `services/web/public/brand/stokora-logo-transparent-fidele.png` (copied verbatim from `07_REFERENCES/branding/stokora-logo-transparent-fidele.png`).
- **Secondary Light-Background Logo:** `services/web/public/brand/stokora-original-fond-blanc.png` (copied verbatim from `07_REFERENCES/branding/stokora-original-fond-blanc.png`).
- **Official Brand Tokens:** Derived directly from `07_REFERENCES/branding/stokora-design-tokens.css`.

### Visual Reference Limitation (Honest Record)
The five external inspiration references named in the brief (Inventa, Lavender, Master Minds ERP, Orbix, Maglo) were **not present as local image files** in the repository or `07_REFERENCES/`. Rather than fabricating mockup copies, the interface applies their documented editorial principles—clean whitespace, disciplined analytical hierarchy, tabular numerals, restrained indigo/navy/slate surfaces, refined component geometry, and purposeful motion—strictly harmonized with STOKORA's approved brand assets.

---

## 2. Design Tokens (`services/web/src/app/globals.css`)

| Token | Value | Semantic Role |
| :--- | :--- | :--- |
| `--stokora-navy` | `#0B153B` | Primary brand headings, active navigation pill, primary CTA |
| `--stokora-violet` | `#6B39D3` | A02 seasonality & commercial event accent |
| `--stokora-blue` | `#267CF6` | Interactive focus ring, links, primary sales series |
| `--stokora-sky` | `#24C5F6` | Active navigation icon highlight |
| `--stokora-surface` | `#F7F8FC` | Application canvas background |
| `--stokora-surface-card` | `#FFFFFF` | Card & table containers |
| `--stokora-border` | `#E2E7F2` | Hairline container & table dividers |
| `--stokora-text` | `#121A36` | Primary editorial body copy |
| `--stokora-text-muted` | `#525E7A` | Secondary labels, provenance metadata |
| `--stokora-success` | `#159875` | Availability & healthy stock state |
| `--stokora-warning` | `#E99824` | Overstock exposure & synthetic-data badge |
| `--stokora-danger` | `#D93848` | Stockout risk & error states |

- **Typography:** `--stokora-font: "Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif` (zero external font network fetches for offline build reproducibility). All numeric KPIs, rates, and MAD amounts enforce `font-variant-numeric: tabular-nums`.

---

## 3. Data Visualization & KPI Semantics

- **Library:** `recharts@3.11.3` (responsive SVG charts, `isAnimationActive={false}` to prevent redundant SVG tweening and layout jitter).
- **Chart Types:**
  - Horizontal bar charts for A01 stockout & overstock rankings (`/`, `/ruptures-surstocks`).
  - Line chart for A01 monthly stockout/overstock trends (`/stocks`).
  - Grouped bar charts for A02 per-site event comparisons (`SIM_SITE_1` vs `SIM_SITE_2` on `/saisonnalite-evenements`) and seasonal volume trends (`/ventes`).
- **KPI Integrity Rules:**
  - Acquisition-cost valuation only (`avg_inventory_value_at_cost`, `immobilized_value_overstock` in `MAD`).
  - Fractional ratios (`comparable_uplift_pct`, `yoy_growth_pct`) formatted once via `formatSignedUpliftRatio()` (`0.4042 → +40,42 %`, never `+4042 %`).
  - Unavailable values rendered explicitly as `"Indisponible"` or `"Indisponible (stock nul)"`, never coerced to `0`.
  - Mandatory `"Association observée"` and `"Calendrier simulé"` badges on all A02 event surfaces.

---

## 4. GSAP Motion Architecture (`gsap@3.15.1` + `@gsap/react@2.1.2`)

- **Single Animation Engine:** Only GSAP is installed (no overlapping animation libraries).
- **Scoped `useGSAP()` Hooks:**
  - Login page (`src/app/connexion/page.tsx`): restrained logo + card entrance timeline (`transform` + `opacity`, `clearProps: "transform"`).
  - Analytical sections (`src/components/MotionSection.tsx`): staggered `0.045 s` reveal of `[data-animate="item"]` containers on initial mount and filter/snapshot transitions.
  - Mobile navigation drawer (`src/components/AppShell.tsx`): mount-gated slide-over reveal (`xPercent: -100 → 0`, `0.24 s`, backdrop fade) with clean DOM unmount on close.
- **Accessibility:** Every GSAP hook checks `window.matchMedia("(prefers-reduced-motion: reduce)")` and skips/instant-completes animations when reduced motion is preferred; CSS `@media (prefers-reduced-motion: reduce)` reinforces zero motion.
