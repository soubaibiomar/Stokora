# STOKORA Performance, Scalability & Resilience Baseline — SEC-01 Cycle 05

**Date:** 2026-12-08  
**Standard:** Universal Performance, Scalability, Reliability and Resilience Engineering Standard V1.0 (`docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md`).  
**Candidate set (`f1`):** `stokora-postgres:sec01-cycle05-f1` (UBI 10 + PGDG 16.16), `stokora-kafka:sec01-cycle05-f1` (Alpine + Temurin 17 JRE), `stokora-connect:sec01-cycle05-f1` (Alpine + JDK 21 + `scheduled.rebalance.max.delay.ms=10000`), `stokora-spark:sec01-cycle05-f1` (UBI 10 + CPython 3.12.16 + Red Hat OpenJDK 21.0.13.1).  
**Evidence:** `${USERPROFILE}/Documents/STOKORA/docs/evidence/sec-01-cycle05-claude/`.

## 1. Summary Verdicts

* **Performance:** **PASS** (within bounded synthetic prototype scope; no formal owner SLO budget set yet).
* **Reliability & Resilience:** **PASS** (partition recovery delay resolved via `scheduled.rebalance.max.delay.ms=10000`; CDC operational health v2 verified over 10-minute idle + real stall; zero data loss or duplicate committed business facts across all 14 matrix scenarios and 20,000-row backlog drain).
* **Scalability:** **PARTIAL (known backlog preserved)** — Gold driver-side `take(10001)` collection, 10,000-row source limit, pandas GX, fixed Spark parallelism (`shuffle.partitions=2`), full Gold recomputation, Delta small-file accumulation, and `maxOffsetsPerTrigger=1000` remain explicitly documented for future volume work.

## 2. Measured Performance & Resource Comparison (Cycle 04 vs Cycle 05 `f1`)

| Metric | Cycle 04 (`u2/c1/c1/s2`, Py 3.13 + Temurin 17) | Cycle 05 (`f1`, Py 3.12 + OpenJDK 21 + 10s rebalance) | Verdict / Note |
|---|---|---|---|
| Image sizes (PG / Kafka / Connect / Spark) | 436 / 548 / 599 / 1,921 MB | **435.9 / 547.7 / 599.0 / 1,822.8 MB** | Spark reduced by ~98 MB on UBI 10 |
| Bootstrap PG + Kafka | 50.8–52.6 s | 56.6 s (single suite run, shared host) | PASS |
| Graceful stop (n = 3) | 5.5–6.1 s | **4.7 / 5.9 / 5.8 s** | PASS (< 45 s limit) |
| Warm start to ready (n = 3) | 39.1–39.2 s | **45.8 / 40.9 / 40.3 s** | PASS (baseline) |
| Frozen STEP 07 forecast (cold / warm / elapsed) | 13.89–14.10 s / 1.80–2.11 s (c1) | **13.88 s / 2.59 s / 20.52 s** (peak 1,226 MiB) | PASS, 4/4 SHA-256 exact match |
| 20,000-row backlog drain | 54.6 s (366 rows/s, 20 batches) | **60.4 s (331.1 rows/s, 20 batches)**, Spark peak 1,637.2 MiB | PASS (single drain, 0 missing/dup, idempotent 10.7 s) |
| Peak container PIDs / JVM threads (20k drain) | 346 threads / 512 PID limit | **348 PIDs / 512 limit, 339 JVM threads** (3 SQL pools capped at 16) | PASS |
| 60 s Connect network partition — task restart | 308.0 / 307.6 s (300 s default) | **17.7 / 18.0 s** (`10000 ms` selected) | **PASS (~17× faster)** |
| 60 s Connect network partition — first delivery | 309.2 / 310.1 s | **19.9 / 19.9 s** | **PASS** |
| 60 s Connect network partition — wait after workload | 232.3 / 230.9 s | **1.1 / 0.9 s** | **PASS** |
| 15 s Connect network partition — task restart | 305.3 s (A) / 37.3 s (B) | **20.3 s** (C) | **PASS** |
| Repeated 5 s cuts (`rep5-C-1`) | — | 0 rebalances, 0 STALLED, 360.3 MiB peak, 26.5 s CPU | **PASS (no rebalance loops)** |
| 60 s Kafka outage (`kdown60-C-1`) | 0.6 s wait after workload | Task restart 30.3 s, wait 0.8 s, 0 missing/dup | **PASS** |
| 60 s PostgreSQL outage (`pgdown60-C-1`) | 0.7 s wait, 140 refused batches | 0 rebalances, 137 refused batches, wait 0.8 s, 0 missing/dup | **PASS** |
| 10-min idle-after-burst + 150 s stall (`idle10m-f1-C`) | v1: 49 false STALLED | **v2: 58/58 `HEALTHY_IDLE`, 0 false STALLED; real stall detected; recovery 24.9 s** | **PASS** |
