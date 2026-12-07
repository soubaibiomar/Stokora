# STOKORA performance and reliability acceptance matrix

Rules: [Performance Standard V1.0](PERFORMANCE_RELIABILITY_STANDARD.md). This matrix holds the current status of each project-specific control. Evidence types: **I** implementation, **F** functional, **S** security, **P** measured performance, **R** reliability. "Baseline" means the last qualified measurement. No numeric budget exists until the owner accepts one (standard §1.2).

Last update: SEC-01 Cycle 03, 2026-12-07. Candidate set `sec01-cycle03-c1` (PostgreSQL, Kafka on Temurin 17, Connect, Spark). It is not adopted; canonical stays on `stokora:local`. Measurements: [Cycle 03 baseline](../../reports/performance/SEC_01_CYCLE_03_BASELINE.md); earlier: [Cycle 02 baseline](../../reports/performance/SEC_01_CYCLE_02_BASELINE.md).

| ID | Domain | Control | Evidence | Status | Current measurement / note | Required next |
| --- | --- | --- | --- | --- | --- | --- |
| A1 | Database | Index integrity after OS/collation change | F, R | PASS | amcheck: 510 B-tree indexes pass before and after the glibc 2.36 → 2.41 move, on two copied clusters. REINDEX + refresh ≤ 0.08 s per database. | Repeat on canonical state at adoption (owner decision) |
| A2 | Database | Identity and slot preserved across image change | F, R | PASS | System ID and `stokora_sales` pgoutput slot unchanged in the migration and upgrade rehearsals | — |
| A3 | Database | Query and transaction latency | P | NOT TESTED | No representative query workload yet | Define once STEP 08+ adds query paths |
| A4 | Database | Connection count per role | I | PLANNED | Roles connect with dedicated least-privilege users; not measured | Measure `pg_stat_activity` under the stream workload |
| B1 | Caching | Application cache | — | N/A | No application cache exists in V1 | — |
| C1 | Networking | Intra-stack bytes | P | PASS (baseline) | Connect rx/tx after seed: 301 / 187 kB, vs 297 / 185 kB in Cycle 01 | Re-measure on topology change |
| C2 | Networking | Public exposure | S | PASS | No published ports; internal networks only (asserted by the plan generator and the security phase) | — |
| D1 | Concurrency | Single-writer and competing-writer rejection | F | PASS | Competing writer denied with no checkpoint | — |
| D2 | Concurrency | Bounded micro-batches | I | PASS | `maxOffsetsPerTrigger=1000`; generator `MAX_BATCH=10_000` | Tune with measured lag |
| E1 | Resilience | Crash before/after Delta commit, replay dedup | F, R | PASS | Version zero on pre-commit crash; replay preserves Delta log bytes | — |
| E2 | Resilience | Expired offsets fail closed | F, R | PASS | Watermark 33 vs checkpoint 28: denied, logs preserved | — |
| E3 | Resilience | Kafka outage backlog recovery | R, P | PASS (baseline) | Cycle 03 c1: Kafka/Connect restart within the stream phase, no loss or duplicate. Offsets resume after CA rotation on a copy (8 → 9, exactly one record). | Add sustained-backlog drain rate (NOT TESTED) |
| E4 | Resilience | Graceful stop within 45 s | R, P | PASS | Cycle 03 c1: 6.1 / 6.6 / 6.4 s (Cycle 02: 4.9–6.4 s) | — |
| E5 | Resilience | Warm restart readiness | R, P | PASS (baseline) | Cycle 03 c1: all ready in 38.3 / 39.5 / 38.3 s (Cycle 02: 38.1–38.7 s; Cycle 01: 37.3–37.9 s) | — |
| E6 | Resilience | Network partition between roles | R | NOT TESTED | Not exercised in Cycle 02 or 03; neither were retry storms | Plan an isolated partition test |
| F1 | Code | Bounded driver-side collection | I | PARTIAL | Gold `take(10001)`, failing above 10,000 rows. Correct for the fixture; a scalability limit for real volume. | Distributed aggregation before real-volume data |
| F2 | Code | Deterministic outputs | F | PASS | Frozen run `ce12a62d…`, all 4 SHA-256 values identical; repeated forecast run ID and bytes identical | — |
| G1 | Infrastructure | Image size | P | PASS (baseline) | Cycle 03 c1: Kafka 548 MB (r3: 577 MB), others unchanged. Cycle 02 release set ≈ 3,459 MB distinct, vs 3,091 MB single image. | Re-measure on base or dependency change |
| G2 | Infrastructure | Reproducible builds | I, S | PASS | Digest-pinned bases, checksummed downloads, hash-locked wheels. Fail-closed apt/apk helpers in every package stage (PostgreSQL, Kafka/Connect base, Spark): 15/15 negative tests. Scan verifier fails on missing analysers and on unscanned or unreviewed embedded SBOMs: 22/22 tests. | Re-review the embedded OpenSSL whenever the `cryptography` wheel changes |
| G3 | Infrastructure | Cold start to healthy | P | PARTIAL | **PERF-02 fixed:** JDK 21 cost about +245 ms per Kafka CLI JVM. Interleaved n = 6 shows cold ready +6.27 s (p = 0.041). Kafka moved to Temurin 17: candidate 44.4 s vs Cycle 01 43.9 s. Residual +2.0 s (p = 0.115), open. PostgreSQL 35.5 s, Connect 21.5 s, Spark 5.2 s. | Re-measure the residual on a quiet host |
| G4 | Infrastructure | Resource limits respected | P | PASS | Cycle 03 c1 peaks: Kafka 68 %, Connect 60 %, Spark 50 %, PostgreSQL 26 %. **PERF-03:** Connect 617 MiB vs 437–449 MiB (n = 1, not isolated). Kafka is throttled for 44–50 s per cold start on JDK 17 (54–60 s on JDK 21). | PERF-03: 3+ runs with `memory.stat`; review the Kafka CPU limit |
| H1 | Frontend | Core Web Vitals, reduced motion | — | N/A | No frontend in V1 yet (AGENTS.md §F future milestone) | Measure LCP/INP/CLS when the frontend starts |
| I1 | ML | Frozen benchmark parity | F | PASS | 783 origins, 16,443 rows, 800 scored per method; naive 0.86125 / 21.2327 %, seasonal 0.03000 / 0.7396 %, moving average 0.73806 / 18.1955 % | — |
| I2 | ML | Forecast duration | P | PASS (baseline) | Cycle 03 c1: cold 13.89–14.10 s, warm 1.80–2.11 s (n = 3, shared host). Cycle 02: 12.88 / 2.06 s. Cycle 01: 12.71 / 1.99 s. | Re-measure on a quiet host | — |
| I3 | ML | MLlib training cost and temporal split | — | PLANNED | STEP 08, blocked | — |
| J1 | Streaming | CDC source-to-Kafka latency | P | PASS (explained, no budget) | **PERF-01 closed.** Interleaved JDK 21 vs 17, 10 + 10 trials: +32 ms, p = 0.296, no JDK effect. Latency is set by Debezium's 500 ms `poll.interval.ms` cycle; 100 ms gives p50 100 ms at +15 % CPU. Post-suite c1 medians: 428 / 503.5 ms. | Owner: set a latency budget, then decide on `poll.interval.ms` |
| J2 | Streaming | Spark batch duration, shuffle and spill | P | NOT TESTED | Workload too small; Spark event logs not enabled | Enable event logs in a qualification profile |
| J3 | Streaming | Delta commit latency and small-file growth | P | NOT TESTED | — | Measure with a volume workload |
| K1 | Observability | cgroup and health evidence per run | I | PASS | `probe.py` records CPU, throttling, memory.peak, io and eth0 per container | Fold into a project script when promoted |
