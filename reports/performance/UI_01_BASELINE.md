# STOKORA — UI-01 Performance & Core Web Vitals Baseline

**Milestone:** `UI-01` (Secure Next.js Business Intelligence Application with GSAP)  
**Frontend Image:** `stokora-web:ui01-s1` (`sha256:4a43e229afbb8a055a8ed4c654879fb775efa443501852fc97577ad38ffb7ad2`, `297,619,875` bytes = `283.8 MiB`)  
**Backend Image:** `stokora-api:api01-s1` (`sha256:7be3ac8e3fb95f6e236409742e5e1ae33ef677620e551177bc57a5cfc28575be`)  
**Measurement Environment:** Live isolated 2-service Docker Compose stack (`infra/compose/ui-qualify.yml`: `stokora-web` 1 CPU / 512 MiB + `stokora-api` 2 CPU / 3328 MiB) tested via real Google Chrome (`tests/integration/ui/test_ui01_browser.mjs`) against materialized DATA-01 `seasonal_ml_s42` (1,096d, `176,592` observable records) and `business_demo_s42` (730d).  
**Evidence:** `${USERPROFILE}\Documents\STOKORA\docs\evidence\ui-01\browser\ui01_browser_results.json`

---

## 1. Core Web Vitals & Initial Load Metrics (Real Chrome, 1440×900)

| Metric | Measured Value | Target / Budget | Status |
| :--- | :---: | :---: | :---: |
| **LCP** (Largest Contentful Paint on `/`) | **356 ms** (`348–512 ms` across runs) | `< 2,500 ms` | **PASS** |
| **CLS** (Cumulative Layout Shift on `/`) | **0.0000** | `< 0.10` | **PASS** |
| **DOMContentLoaded** | **68 ms** | `< 1,000 ms` | **PASS** |
| **Login submit → live KPI cards rendered** | **1,090 ms** | `< 5,000 ms` | **PASS** |
| **Initial API requests on `/`** | **2** (`dashboard/overview` → `metadata/filters`) | Bounded, no N+1 | **PASS** |
| **Static JS chunks (`.next/static/chunks/*.js`)** | **19 chunks · 1,253.2 KB uncompressed** (includes Next.js runtime, React 19, Recharts, GSAP) | Minimal dependency set | **MEASURED** |
| **Broken images / Uncaught page errors** | **0 / 0** | `0` | **PASS** |

*Note:* INP (Interaction to Next Paint) requires extended real-user interaction histograms and is not fabricated here; interactive filter/tab/pagination/drawer transitions completed cleanly without main-thread stalls.

---

## 2. Responsive Layout Verification (6 Required Viewports)

| Viewport | Width × Height | Measured `scrollWidth` | Horizontal Overflow | Status |
| :--- | :---: | :---: | :---: | :---: |
| Mobile small | `360 × 800` | `360 px` | `false` | **PASS** |
| Mobile standard | `390 × 844` | `390 px` | `false` | **PASS** |
| Tablet | `768 × 1024` | `768 px` | `false` | **PASS** |
| Laptop | `1024 × 768` | `1024 px` | `false` | **PASS** |
| Desktop | `1440 × 900` | `1440 px` | `false` | **PASS** |
| Wide desktop | `1920 × 1080` | `1920 px` | `false` | **PASS** |

---

## 3. Frontend Optimizations Verified During UI-01 Qualification

1. **Cold-start API contention elimination (`src/app/page.tsx`):** Sequencing `GET /api/v1/metadata/filters` after `GET /api/v1/dashboard/overview` prevented two heavy cold Spark/Delta scans from competing on the 2-CPU API container during initial login.
2. **Route-transition session stability (`src/components/SessionContext.tsx`):** Preventing redundant `/api/auth/session` fetches on client-side navigations eliminated mid-flight `AbortController` cancellations and duplicate API calls across route changes.
3. **Zero-CLS chart rendering:** Disabling Recharts' internal bar/line tweening (`isAnimationActive={false}`) eliminated chart-draw latency and reduced CLS from `0.0086` to **`0.0000`**, leaving GSAP as the single coordinated motion engine.
4. **Identity-scoped client cache (`src/lib/api-client.ts`):** 15 s TTL with in-flight deduplication and full cache wipe on logout or tenant change.
