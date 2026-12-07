# STOKORA performance and reliability acceptance matrix

Rules: [Performance Standard V1.0](PERFORMANCE_RELIABILITY_STANDARD.md). This matrix holds the current status of each project-specific control. Evidence types: **I** implementation, **F** functional, **S** security, **P** measured performance, **R** reliability. "Baseline" means the last qualified measurement. No numeric budget exists until the owner accepts one (standard §1.2).

Last update: SEC-01 Cycle 02, 2026-12-07. Release set: PostgreSQL r6, Kafka r3, Connect r3, Spark r6. Measurements: [Cycle 02 baseline](../../reports/performance/SEC_01_CYCLE_02_BASELINE.md).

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
| E3 | Resilience | Kafka outage backlog recovery | R, P | PASS (baseline) | 4 queued changes delivered after Kafka restart, no loss or duplicate | Add sustained-backlog drain rate |
| E4 | Resilience | Graceful stop within 45 s | R, P | PASS | 4.9–6.4 s (n = 3) | — |
| E5 | Resilience | Warm restart readiness | R, P | PASS (baseline) | All ready in 38.1–38.7 s (n = 3), vs 37.3–37.9 s in Cycle 01 | — |
| E6 | Resilience | Network partition between roles | R | NOT TESTED | Not exercised in this cycle | Plan an isolated partition test |
| F1 | Code | Bounded driver-side collection | I | PARTIAL | Gold `take(10001)`, failing above 10,000 rows. Correct for the fixture; a scalability limit for real volume. | Distributed aggregation before real-volume data |
| F2 | Code | Deterministic outputs | F | PASS | Frozen run `ce12a62d…`, all 4 SHA-256 values identical; repeated forecast run ID and bytes identical | — |
| G1 | Infrastructure | Image size | P | PASS (baseline) | Release set ≈ 3,459 MB distinct, vs 3,091 MB single image (+12 %) | Re-measure on base or dependency change |
| G2 | Infrastructure | Reproducible builds | I, S | PASS | Digest-pinned bases, checksummed downloads, hash-locked wheels; `apt-get update --error-on=any` in the PostgreSQL stage | Apply `--error-on=any` to the Spark stage at its next rebuild; fail scans automatically when an expected analyser type is missing |
| G3 | Infrastructure | Cold start to healthy | P | PARTIAL | PostgreSQL 35.5–45.6 s (10 s healthcheck granularity); Kafka 49.6–50.2 s vs 43.9 s (**PERF-02**, +6 s); Connect 21.3 s; Spark 5.2 s | Repeat the Cycle 01 baseline ×3; profile Kafka JVM start under its 1 CPU limit |
| G4 | Infrastructure | Resource limits respected | P | PASS | Highest memory peak 48 % (Spark); Kafka is the most CPU-throttled role | Review the Kafka CPU limit with measurements |
| H1 | Frontend | Core Web Vitals, reduced motion | — | N/A | No frontend in V1 yet (AGENTS.md §F future milestone) | Measure LCP/INP/CLS when the frontend starts |
| I1 | ML | Frozen benchmark parity | F | PASS | 783 origins, 16,443 rows, 800 scored per method; naive 0.86125 / 21.2327 %, seasonal 0.03000 / 0.7396 %, moving average 0.73806 / 18.1955 % | — |
| I2 | ML | Forecast duration | P | PASS (baseline) | Cold 12.88 s, warm 2.06 s, vs 12.71 / 1.99 s in Cycle 01 | — |
| I3 | ML | MLlib training cost and temporal split | — | PLANNED | STEP 08, blocked | — |
| J1 | Streaming | CDC source-to-Kafka latency | P | **FAIL (regression open)** | Median 594 / 606 ms vs 472 / 360 ms in Cycle 01 (n = 40 each). The increase sits in the Debezium → Kafka producer segment (**PERF-01**). | Isolate JDK 17 vs 21 for Connect, then producer and poll settings; fix or owner-accepted justification |
| J2 | Streaming | Spark batch duration, shuffle and spill | P | NOT TESTED | Workload too small; Spark event logs not enabled | Enable event logs in a qualification profile |
| J3 | Streaming | Delta commit latency and small-file growth | P | NOT TESTED | — | Measure with a volume workload |
| K1 | Observability | cgroup and health evidence per run | I | PASS | `probe.py` records CPU, throttling, memory.peak, io and eth0 per container | Fold into a project script when promoted |
