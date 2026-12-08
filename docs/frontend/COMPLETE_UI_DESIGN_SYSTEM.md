# STOKORA — Complete UI Design System (`STEP 10`)

- **Brand Assets (Approved & Preserved):** `services/web/public/brand/stokora-logo-transparent-fidele.png` (verified `naturalWidth = 1230` in Chrome) and `stokora-original-fond-blanc.png`.
- **Palette & Tokens (`services/web/src/app/globals.css`):** Deep Navy (`--stokora-navy`), Brand Violet (`--stokora-violet`), Sky Accent (`--stokora-sky`), restrained Slate surfaces (`--stokora-surface`, `--stokora-surface-subtle`), hairline borders (`--stokora-border`), semantic status tones (`emerald`, `amber`, `rose`). Zero neon glow, zero excessive gradients, zero decorative fake KPIs.
- **Navigation Architecture (`AppShell.tsx`):** Four grouped French sections:
  1. **Analytique (A01 & A02):** `Vue d'ensemble` (`/`), `Gestion des stocks` (`/stocks`), `Ruptures et surstocks` (`/ruptures-surstocks`), `Analyse des ventes` (`/ventes`), `Saisonnalité & événements` (`/saisonnalite-evenements`).
  2. **Prévisions (P01 & P02):** `Prévisions 7 jours` (`/previsions`), `Prévisions saisonnières` (`/previsions-saisonnieres`).
  3. **Décisions (D01):** `Réapprovisionnement` (`/reapprovisionnement`), `Validations & Audit` (`/decisions`).
  4. **Compte:** `Profil et paramètres` (`/parametres`), plus `/connexion`.
- **GSAP Motion System (`MotionSection.tsx`, `AppShell.tsx`):** Scoped `useGSAP` hooks on transforms & opacity only, automatic cleanup on unmount, and explicit `prefers-reduced-motion: reduce` bypass verified in Chrome.
- **Responsive Grid:** Verified `0 px` horizontal overflow across `360`, `390`, `768`, `1024`, `1440`, and `1920 px` viewports with adaptive mobile navigation drawer and scrollable data tables.
