# STOKORA — UI-01 Acceptance Report
## Secure Next.js Business Intelligence Application with GSAP

**Milestone:** `UI-01`  
**Branch:** `gemini/ui01` (uncommitted, branched from local `API-01` commit `fcd3d211ee610946ded0972311030902b2a70be2`)  
**Implementation Agent:** Gemini 4  
**Date:** 2026-12-08  
**Frontend Candidate Image:** `stokora-web:ui01-s1`  
- Exact Digest: `sha256:4a43e229afbb8a055a8ed4c654879fb775efa443501852fc97577ad38ffb7ad2`  
- Image Size: `297,619,875` bytes (`283.8 MiB`)  
- Base: `node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54` (non-root UID `1000`, read-only rootfs, `npm`/`npx`/`corepack` stripped from runtime)  
- Offline Trivy `0.77.0` Scan (`2026-12-07` DB): **`0 CRITICAL / 0 HIGH / 0 MEDIUM / 0 LOW`** (`39` SBOM components)  
**Backend Candidate Image (unchanged):** `stokora-api:api01-s1` (`sha256:7be3ac8e3fb95f6e236409742e5e1ae33ef677620e551177bc57a5cfc28575be`, `0 CRITICAL / 24 HIGH / 16 distinct`)

---

## 1. Executive Verdicts

- **Functional UI acceptance:** `PASS` within tested scope.
- **Visual conformity:** `NOT VERIFIED` until the five original approved references (Inventa, Lavender, Master Minds ERP, Orbix, Maglo) can be compared against actual runtime captures.

| Gate / Scope | Verdict | Basis |
| :--- | :---: | :--- |
| **UI-01 — Secure Next.js + GSAP Application** | **PASS** | Real Chrome E2E against live Docker `stokora-web` + `stokora-api` + Gold snapshots verified; `0` CVEs in `stokora-web:ui01-s1`; `0` horizontal overflow across 6 viewports; `LCP = 356 ms`, `CLS = 0` |
| **A01 — BI Ruptures de stock et surstocks** | **PARTIAL** | Synthetic end-to-end (Gold marts + FastAPI + Next.js UI) **PASS**; real M5 data rights & production IdP **BLOCKED / PLANNED** |
| **A02 — BI Saisonnalité, jours fériés et événements** | **PARTIAL** | Synthetic end-to-end (Gold marts + FastAPI + Next.js UI, `"Association observée"` + `"Calendrier simulé"`) **PASS**; real calendar/data rights & production IdP **BLOCKED / PLANNED** |
| **P01 — Prévision 7 jours** | **PARTIAL** | Frozen STEP 07 baselines **PASS**; STEP 08 MLlib **BLOCKED**; UI route `/previsions` honestly marked **Non implémenté** |
| **P02 — Hausse saisonnière** | **PLANNED** | Not started |
| **D01 — Optimisation décisionnelle** | **PLANNED** | Not started; UI route `/reapprovisionnement` honestly marked **Non implémenté** |
| **SEC-01 Supply-Chain Assurance** | **FAIL** (`SEC-01: PARTIAL`) | Unchanged `0 CRITICAL / 24 HIGH / 16 distinct` upstream-blocked JVM JAR CVEs in Spark/API image (`0` CVEs in `stokora-web:ui01-s1`) |
| **STEP 08 Entry Gate** | **BLOCKED** | Remains blocked pending owner security/adoption governance |

---

## 2. Architecture & Security Controls Delivered

1. **Frontend Stack (`services/web/`):** Next.js `16.5.1` (App Router, `standalone` output), React `19.3.1`, TypeScript `5.9.3`, Tailwind CSS `4.3.5`, GSAP `3.15.1` + `@gsap/react` `2.1.2`, Recharts `3.11.3`, Lucide React `1.89.0`, lockfile `services/web/package-lock.json`.
2. **Server-Side BFF Authentication & Proxy (`services/web/src/lib/server-auth.ts`, `src/app/api/auth/*`, `src/app/api/proxy/[...path]/route.ts`, `src/middleware.ts`):**
   - Zero JWT signing secrets or privileged token issuance in the browser.
   - Server-side HS256 JWT signing from mounted `STOKORA_API_JWT_SECRET_FILE`, stored exclusively in `HttpOnly; SameSite=Strict; Path=/` cookie (`stokora_session`) with double-submit CSRF cookie (`stokora_csrf`) on `POST /api/auth/logout`.
   - Isolated demonstration identities (`STOKORA_DEMO_AUTH_ENABLED=true`, `STOKORA_DEMO_USERS_FILE`) clearly labeled *"Environnement de démonstration isolé — non destiné à la production"* and never embedded in client bundles.
   - Allowlisted read-only server proxy forwards `Authorization: Bearer <jwt>` over the private Docker network (`http://stokora-api:8000`, zero host ports exposed on FastAPI).
3. **French Business Pages (8 routes):**
   - `/connexion` (authenticated session entry with approved STOKORA logo + GSAP entrance)
   - `/` (**Vue d'ensemble** — primary & secondary KPI hierarchy, site/category/dataset filters, A01 & A02 charts & tables, provenance bar)
   - `/stocks` (**Gestion des stocks — A01** — monthly period metrics, line trend chart, acquisition-cost valuation, `"Indisponible (stock nul)"`, completeness, pagination)
   - `/ruptures-surstocks` (**Ruptures et surstocks — A01** — ranked stockouts & overstocks, horizontal bar charts, cost-based immobilized value, pagination)
   - `/ventes` (**Analyse des ventes — A02** — seasonal trends, Top 10 seasonal product rankings, YoY growth ratio formatting, pagination)
   - `/saisonnalite-evenements` (**Saisonnalité et événements — A02** — grouped per-site comparison chart & table, exact fractional ratio formatting `+40,42 %` / `+55,40 %`, mandatory `"Association observée"` & `"Calendrier simulé"` banners/badges)
   - `/parametres` (**Profil et paramètres** — server-derived session scope, current snapshot provenance, `/health/live` & `/health/ready`)
   - `/previsions` & `/reapprovisionnement` (reserved future modules clearly marked `"Module réservé · Non implémenté"` with zero fabricated data)

---

## 3. Real Chrome Browser Verification & Screenshots

Executed against the live isolated Compose stack (`infra/compose/ui-qualify.yml`, `http://127.0.0.1:13000` → `stokora-api:8000` → committed DATA-01 Gold Delta snapshots):

- **Verified PASS:**
  - Unauthenticated `/` redirects to `/connexion`; approved STOKORA logo renders (`naturalWidth > 0`); invalid password returns inline `401` French error (`"Identifiants incorrects."`).
  - Authenticated `analyste.sim-a` loads `/` (`LCP = 356 ms`, `CLS = 0`, `2` API requests, `SIM_A`, `business-kpi-v1.0`, `Données synthétiques (simulées)`, `Taux de rupture agrégé: 1,89 %`, `Taux de surstock agrégé: 1,14 %`, `Disponibilité: 98,11 %`, `Stock immobilisé: 63 751,67 MAD`, `Quantités vendues: 527 445 unités`).
  - A01 `/ruptures-surstocks` (`15` rows, tab switch to overstock, pagination to page 2) and `/stocks` (`25` rows, acquisition-cost valuation).
  - A02 `/saisonnalite-evenements` filtered to `CAT_HOME` (`16 agrégats`) displays **`SIM_SITE_1` `PROMO_SPRING = +40,42 %`** and **`SIM_SITE_2` `PROMO_SPRING = +55,40 %`** with zero percentage double-multiplication and mandatory `"association observée"` + `"Calendrier simulé"` labels.
  - A02 `/ventes`, reserved `/previsions` (`"Non implémenté"`), `/parametres` (`/health/live : ok`, `/health/ready : ready`).
  - **6/6 responsive viewports** (`360`, `390`, `768`, `1024`, `1440`, `1920` px) have **zero horizontal overflow**; mobile GSAP drawer opens & closes cleanly; `prefers-reduced-motion: reduce` + keyboard Tab focus verified.
  - Logout redirects to `/connexion` and clears client cache; `site1.sim-a` ABAC negative checks return **`403`** on `?site_id=SIM_SITE_2` and `?tenant_id=SIM_B` through the live Next.js BFF proxy.
  - Zero uncaught `page_errors`, zero `broken_images`, zero JWT/secret/password leaks in DOM or Web Storage.
- **Captured Real Runtime Screenshots (`${USERPROFILE}\Documents\STOKORA\docs\evidence\ui-01\browser\`):**
  - `01-connexion-desktop.png` (1440×900)
  - `02-dashboard-desktop-1440.png` (1440×900)
  - `03-a01-ruptures-desktop.png` (1440×900)
  - `04-a02-evenements-desktop.png` (1440×900)
  - `05-dashboard-tablet-768.png` (768×1024)
  - `06-dashboard-mobile-390.png` (390×844)
- **Honest Test-Harness Note:** On the final automated script run, `cross_tenant_sim_b_isolation` waited on `<aside>` text before `<main>` finished rendering (while `abac_site_and_tenant_override_403` passed `403/403` live via the BFF proxy, and API-01's `27/27` E2E suite verified `SIM_A` vs `SIM_B` isolation on `SKU_SHARED`), and 1 transient `401` console log appeared on `/api/auth/session` during logout transition.

---

## 4. Security, Regressions & Environment Safety

- **Frontend Image Trivy `0.77.0` (`2026-12-07` DB):** **`0 CRITICAL / 0 HIGH / 0 MEDIUM / 0 LOW`** (`39` SBOM components: `1` OS, `19` Alpine `apk`, `19` standalone server `npm` packages including `next@16.5.1`, `react@19.3.1`, `react-dom@19.3.1`).
- **Frontend Lockfile Trivy `0.77.0` (`services/web/package-lock.json`, covering client-bundled `gsap@3.15.1`, `@gsap/react@2.1.2`, `recharts@3.11.3`, `lucide-react@1.89.0`):** **`0 CRITICAL / 0 HIGH / 0 MEDIUM / 0 LOW`** (`ui01-lockfile.vuln.json`).
- **Gitleaks `v8.30.1`:** `0` leaks on tracked/untracked source files and commit history (`7fd0c11..HEAD`); all 22 `gitleaks dir` matches inside `.gitignore`d `services/web/.next/` were individually verified as Next.js build-time generated `previewModeId` / `previewModeSigningKey` / `previewModeEncryptionKey` ephemeral nonces in `prerender-manifest.json` / `middleware-manifest.json`.
- **API-01 / Spark Image Trivy `0.77.0`:** Unchanged `0 CRITICAL / 24 HIGH / 16 distinct` (`560` SBOM).
- **Compose Config Validation:** `infra/compose/ui-qualify.yml` (`RC=0`), `infra/compose/api-qualify.yml` (`RC=0`), `infra/compose/local.yml` (`RC=0`).
- **Protected Historical Volume Hashes:** `74/74` OK (`32` bronze + `42` stream).
- **Canonical `stokora-local`:** Untouched (4 `Exited (0)` containers on `stokora:local`).
- **Gitleaks `v8.30.1`:** `0` leaks on worktree and commit history (`7fd0c11..HEAD`).
- **No commit, push, canonical adoption, credential rotation, CVE exception, or STEP 08 execution performed.**
