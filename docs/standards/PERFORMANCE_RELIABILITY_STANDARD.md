# STOKORA performance, scalability, reliability and resilience standard (V1.0)

**Status.** Permanent project standard, adopted in SEC-01 Cycle 02. It applies to every STEP from now on, alongside `AGENTS.md`. Measured results live in [the acceptance matrix](PERFORMANCE_ACCEPTANCE_MATRIX.md) and in `reports/performance/`. This document holds rules, not results.

## 1. Principles

1. **Measure before claiming.** A control is PASS only with a recorded command, environment, workload, sample count and raw output. Functional success never implies performance success.
2. **No invented targets.** A numeric budget exists only once a measured baseline exists and the owner has accepted it. Until then, the gate is *non-regression against the last qualified baseline*.
3. **Like for like.** Compare equal workloads, data, hardware, Docker resources, warm-up state and image scope. A split-image total is never compared with a single shared image without stating the scope difference.
4. **Percentiles only when they mean something.** Report p50/p95/p99 when a phase has at least 20 samples (p99: at least 100). Below that, report each sample with min, median and max.
5. **Proportionate engineering.** Introduce no service, cache, queue, orchestrator or dependency without a measured bottleneck that needs it. Redis, Kubernetes and extra databases are out of scope for the local profile.
6. **16 GB laptop profile.** Run one stack at a time. Keep the declared container limits (PostgreSQL 768 MiB / 1 CPU, Kafka 1 GiB / 1 CPU, Connect 1 GiB / 1 CPU, Spark 3.25 GiB / 2 CPU) unless a measured need justifies a change.

## 2. Statuses

`PASS` · `PARTIAL` · `FAIL` · `NOT TESTED` · `BLOCKED` · `PLANNED` · `N/A` (with a written justification). Evidence types are kept separate: **implementation** (code or configuration exists), **functional** (behaviour verified), **security** (scan or attack test) and **measured performance** (numbers with a protocol).

## 3. Applicability to STOKORA

| Domain | Applies now | Project-specific controls |
| --- | --- | --- |
| A. Database and data access | Yes | Connection count per role; SCRAM/TLS handshake cost; index integrity (amcheck) after OS or collation changes; logical slot retention; migration duration. |
| B. Caching and consistency | Limited | No application cache exists. Spark caching is allowed only inside a job with explicit unpersist. Delta snapshots are the consistency boundary. |
| C. API, networking, communication | Limited | No public API in V1. Measure intra-stack bytes (eth0 counters) and TLS/SASL handshake overhead. Connect REST is mTLS-only and internal. |
| D. Asynchronous processing and concurrency | Yes | Bounded Kafka micro-batches; single-writer locks for Bronze/Gold; competing-writer rejection; bounded retries. |
| E. Distributed reliability and resilience | Yes | Readiness distinct from liveness; dependency ordering; restart policy `on-failure:2`; crash before/after commit; replay idempotence; expired-offset fail-closed; graceful SIGTERM within 45 s. |
| F. Application code and algorithms | Yes | No unbounded driver-side `collect()` on growing data; explicit row limits must be justified and tested; deterministic outputs (hash parity). |
| G. Infrastructure and deployment | Yes | Image size and shared layers; build reproducibility (digest pins, checksums, hash locks); cold and warm startup; read-only roots; tmpfs sizes; resource limits; no global prune. |
| H. Frontend and mobile | Future | Core Web Vitals (LCP, INP, CLS), GSAP with `prefers-reduced-motion`, no layout thrashing. Not applicable until the frontend milestone. |
| I. AI and machine learning | Partly | Baselines now: forecast duration and frozen metric parity. MLlib training cost, temporal split integrity and the frozen test set apply from STEP 08. |
| J. Data engineering and streaming | Yes | CDC source-to-Kafka latency; consumer lag and backlog recovery; rows per second; shuffle and spill; Delta commit latency; small-file growth; checkpoint size. |
| K. Observability and performance testing | Yes | cgroup v2 counters (CPU, throttling, memory peak, block I/O), eth0 counters, Spark job durations, Docker health timeline; evidence kept with each run. |

## 4. Mandatory measurements per change type

| Change | Minimum measured evidence |
| --- | --- |
| Base image, OS, JDK, Python or dependency update | Image size and layer sharing; cold and warm start-to-ready per service; CPU time and memory peak of the regression workload; frozen forecast parity and duration. |
| Streaming, CDC or Kafka configuration | CDC latency samples; offsets and lag before and after; replay duration; crash-recovery time. |
| Spark, Delta, Gold or features | Job duration (cold and warm), rows processed, shuffle read/write, spill, Delta commit count and file count. |
| PostgreSQL schema, migration or collation | Migration duration, amcheck result, query plans of the touched statements, slot and identity preservation. |
| Frontend (future) | Lighthouse or WebPageTest run on desktop and mobile profiles; INP from interaction traces; reduced-motion check. |

## 5. Regression policy

* A change that worsens a measured metric by more than the observed run-to-run spread of the baseline is a **regression** and needs either a fix or an owner-accepted justification recorded in the report.
* Security fixes are not rejected for a performance regression alone. The trade-off is recorded and escalated.
* A test is never removed or weakened to hide unavailability, slowness or failure.

## 6. Separate acceptance gates

1. **Functional** — STEP 01–07 regression and frozen parity.
2. **Security** — scanner thresholds, TLS/SASL/mTLS/ACL and tenant isolation.
3. **Performance** — non-regression against the qualified baseline under §1.
4. **Reliability** — restart, crash, replay and dependency-loss behaviour with measured recovery time.

Passing one gate never implies another. The SEC-01 verdict is governed by the security gate.
