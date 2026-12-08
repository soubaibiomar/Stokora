# STOKORA — STEP 10 Browser & Bundle Performance Baseline

**Milestone:** STEP 10 — Complete Next.js + GSAP Business Application
**Date:** 2026-12-08
**Environment:** Isolated 3-service Docker Compose (`infra/compose/step10-qualify.yml`: `stokora-postgres:sec01-cycle05-f1` + `stokora-api:step09-s1` + `stokora-web:step10-s1` on `127.0.0.1:3010`), measured via **real Google Chrome CDP** (`1440×900`).

---

## 1. Real Chrome Core Web Vitals & Page Timings

| Metric / Page | Measured Value | Notes |
|---|---|---|
| Dashboard `/` (`Vue d'ensemble`) **LCP** | **`244 ms`** | Real Chrome `largest-contentful-paint` observer (`252 ms` on run 1) |
| Dashboard `/` **CLS** | **`0.0213`** | Real Chrome `layout-shift` observer (`0.0010` on run 1; well below `0.10`) |
| Dashboard `/` **DOMContentLoaded** | **`26 ms`** | `35 ms` on run 1 |
| Dashboard `/` **Initial `/api/proxy/` calls** | **`4`** | Overview + filters + forecast metadata + pending decisions count |
| Dashboard `/` **INP** | `NOT TESTED` | Not measured under synthetic automated script (honest reporting) |
| P01 `/previsions` full render (incl. 2 Recharts SVGs) | **`2,554.5 ms`** | Includes cold `/forecasts/weekly` + `/forecasts/daily` |
| D01 `/reapprovisionnement` live HiGHS optimize + persist | **`1,062.0 ms`** | End-to-end Browser → BFF → FastAPI → Delta + HiGHS + PostgreSQL (`2,123.6 ms` cold on run 1) |
| Broken images / Console errors / Uncaught page errors | **`0 / 0 / 0`** | Across all tested routes and viewports |

## 2. JavaScript Bundle & Image Footprint

- **Frontend Image:** `stokora-web:step10-s1` (`298,229,090` bytes, Node `24-alpine`, non-root, read-only rootfs, zero npm/npx/corepack in runtime).
- **Static Client Chunks (`/app/.next/static/chunks`):** **`1.5 MB`** total across **`27`** chunks (`16/16` Next.js 16.5.1 routes compiled cleanly in `2.4 s`, TypeScript `3.6–4.0 s`). Zero new npm dependencies added over UI-01.
