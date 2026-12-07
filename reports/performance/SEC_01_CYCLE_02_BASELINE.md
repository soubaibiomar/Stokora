# SEC-01 Cycle 02: performance and reliability baseline (Cycle 01 image vs Cycle 02 release set)

**Status:** measured on 2026-12-07 under [Performance Standard V1.0](../../docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md). **Performance gate: PARTIAL.** Most metrics show no regression. One reproducible CDC latency regression in the Connect segment is open, and Kafka cold-start shows a small, single-sample regression. Neither result is waived.

## 1. Scope and protocol

| Item | Value |
| --- | --- |
| Before | `stokora:sec01-cycle01-rebuild` (`sha256:be92f2dd…`, 3.09 GB). This is a rebuild of the Cycle 01 Dockerfile at `a60913a`. Its CRITICAL/HIGH set is identical to the retained Cycle 01 scan. All four roles run this one image under the Cycle 01 Compose file (`git show a60913a:infra/compose/local.yml`). |
| After (release set) | `stokora-postgres:sec01-cycle02-r6` (`e52ab15f…`), `stokora-kafka:sec01-cycle02-r3` (`e2f14dc4…`), `stokora-connect:sec01-cycle02-r3` (`58d47f08…`), `stokora-spark:sec01-cycle02-r6` (`0660591b…`) |
| Extra Cycle 02 runs (spread) | r5: PostgreSQL r5 + Spark r5. r6: PostgreSQL r6 + Spark r5. Kafka and Connect are identical in every run. |
| Host | Windows 11 laptop, 16 GB RAM, Docker Desktop 29.9.3 (WSL 2, cgroup v2). One stack at a time. |
| Limits (unchanged) | PostgreSQL 768 MiB / 1 CPU, Kafka 1 GiB / 1 CPU, Connect 1 GiB / 1 CPU, Spark 3.25 GiB / 2 CPU |
| Workload | Identical driver `run_suite.sh` on fresh disposable Compose projects. Phases run in order: bootstrap, seed (28 synthetic rows, two tenants), cold Connect/Spark, security, stream (CDC snapshot, mutations, crashes, replay), Gold, retention, frozen STEP 07 benchmark, lifecycle, then 3× graceful stop and warm start. The Cycle 01 run skips the security phase: it is functional-only and the legacy credentials differ. |
| Counters | cgroup v2 `cpu.stat`, `memory.peak`, `io.stat` and eth0 counters per container (`probe.py`), Docker health timeline, wall-clock phase timings. |
| Sample sizes | Phase timings: n = 1 per run (Cycle 01) and n = 3 runs (Cycle 02). Warm starts: n = 3 per stack. CDC latency: n = 25 + 40 + 40 per stack. Percentiles are reported only where n ≥ 20. |

Evidence for every number lives in the engineering checkout under `docs/evidence/sec-01-cycle02-claude/runs/{cycle01,r5,r6,r7}/`. That evidence is unpublished.

## 2. Image storage

| Scope | Size |
| --- | --- |
| Cycle 01 single image | 3,091 MB (57 layers) |
| Release set, sum of image sizes | PostgreSQL 726 + Kafka 577 + Connect 599 + Spark 1,952 = 3,855 MB |
| Release set, distinct on disk | ≈ 3,459 MB. Kafka and Connect share 6 layers (308.3 MB). PostgreSQL and Spark share the Trixie base layer (87.7 MB). |
| Difference | ≈ +368 MB (+12 %) for role isolation. Each role carries only its own runtime: the Spark image holds no Kafka broker, and PostgreSQL holds no JVM. |

The PostgreSQL r6 image is 23 MB larger than r5 because r6 really applies the Debian security upgrades (see the audit, §4.1).

## 3. Phase durations (seconds)

| Phase | Cycle 01 | Cycle 02 r5 | r6 | r7 (release) | Reading |
| --- | --- | --- | --- | --- | --- |
| Bootstrap PostgreSQL + Kafka (fresh volumes) | 50.4 | 56.5 | 55.9 | 56.9 | **+6 s, reproduced in 3/3 Cycle 02 runs.** It follows Kafka readiness (§4). |
| Seed + cold Connect/Spark | 27.8 | 28.4 | 28.2 | 28.3 | Flat |
| Security checks | not run | 8.3 | 9.1 | 7.9 | n/a |
| Stream (snapshot, CDC, crashes, replay) | 126.2 | 135.5 | 133.5 | 131.9 | +5–9 s. Includes the Kafka/Connect restarts. Within one stream run's restart variance; not attributed. |
| Gold (contracts, GX, oracle, leakage) | 122.0 | 116.6 | 116.3 | 115.8 | −5 s |
| Retention | 15.6 | 16.6 | 17.5 | 17.9 | +1–2 s |
| Frozen STEP 07 benchmark | 30.8 | 31.7 | 30.9 | 30.8 | Flat |
| Lifecycle (generator, idempotent replay, restart) | 48.3 | 49.7 | 49.1 | 48.6 | Flat |
| Graceful stop (3 samples) | 4.2 / 5.7 / 6.3 | 5.3 / 5.3 / 5.8 | 5.8 / 6.5 / 4.9 | 6.4 / 5.0 / 6.4 | Flat; all well inside the 45 s grace |

Frozen forecast job internals (r7 vs Cycle 01): cold 12.88 s vs 12.71 s, warm 2.06 s vs 1.99 s, elapsed 18.44 s vs 18.86 s. Driver peak 1,283 MB vs 1,167 MB. Run ID `ce12a62d…` and all four output hashes are identical.

## 4. Startup and readiness

| Measure | Cycle 01 | Release set (r7) | Note |
| --- | --- | --- | --- |
| Cold first start to healthy, PostgreSQL | 35.5 s | 45.6 s (r6: 35.5 s) | The healthcheck runs every 10 s, so this value moves in 10 s steps. r6 matches Cycle 01. **Not a regression.** |
| Cold first start to healthy, Kafka | 43.9 s | 50.2 s (r5 49.6, r6 49.6) | **+6 s, consistent across 3 Cycle 02 runs; n = 1 for Cycle 01.** Kafka is CPU-throttled during JVM start-up at its 1 CPU limit (53 s throttled time by the end of bootstrap, vs 43 s for Cycle 01). The Kafka role now runs JDK 21 instead of JDK 17. Recorded as open performance item PERF-02. |
| Cold first start to healthy, Connect / Spark | 20.9 s / 5.2 s | 21.3 s / 5.2 s | Flat |
| Warm start, all four ready (3 samples) | 37.9 / 37.3 / 37.3 s | 38.6 / 38.1 / 38.7 s | +~1 s. Of this, 35 s is `compose up --wait` honouring dependency health. |

## 5. CDC source-to-Kafka latency

**Protocol.** Single-row autocommit inserts are made with every role up. Spacing is randomised (0.3–1.2 s) so samples do not phase-lock to Debezium's 500 ms poll. Latency is the Kafka record CreateTime, stamped by the Connect producer, minus Debezium `source.ts_ms` (the PostgreSQL commit time). `cdc_decompose.py` splits this at Debezium's envelope `ts_ms` (processing time).

| Run (n = 40 each) | min | median | p95 | max |
| --- | --- | --- | --- | --- |
| Cycle 01, sample A | 88 | 472 | 887 | 936 |
| Cycle 01, sample B | 59 | 360 | 743 | 928 |
| Release r7, sample A | 320 | 594 | 868 | 888 |
| Release r7, sample B | 234 | 606 | 842 | 986 |

| Segment (median, ms) | Cycle 01 A / B | r7 A / B |
| --- | --- | --- |
| PostgreSQL commit → Debezium processing | 289 / 227 | 245 / 216 |
| Debezium processing → Kafka producer record | **125 / 94** | **382 / 385** |

**Finding PERF-01 (open).** Median end-to-end latency rose by roughly 130–245 ms (≈ +35–65 %). The increase sits entirely in the Connect-worker segment. Debezium 3.7.1, the PostgreSQL JDBC driver 42.7.13 and Kafka 4.3.2 (`connect-runtime`, `kafka-clients`) are identical in both runtimes. The JVM differs: 17.0.21 → 21.0.12.1. The connector and worker configuration code is unchanged. **The root cause is not established.** The worst case is unchanged (p95 below 0.9 s, max below 1 s in both). The first, fixed-spacing probe (n = 25) also showed the shift: medians 101 ms vs 288 ms. Remediation must be measured, not assumed: next, compare Connect on JDK 17 vs 21 with the same config, then producer `linger.ms` and the Debezium `poll.interval.ms` / queue settings.

The suite's own `cdc_latency` phase (≈ 10.7–11.0 s for 4 changes) measures **backlog recovery after a deliberate Kafka outage**, not steady-state latency. Those changes are committed while Kafka is stopped. It is reported as recovery time in §7.

## 6. CPU, memory, I/O and network

| Measure (max over run) | Cycle 01 | r7 |
| --- | --- | --- |
| memory.peak, PostgreSQL | 267 MiB | 137 MiB |
| memory.peak, Kafka | 711 MiB | 657 MiB |
| memory.peak, Connect | 513 MiB | 449 MiB |
| memory.peak, Spark (Gold/retention) | 1,740 MiB | 1,584 MiB |
| Spark CPU throttled time by end of retention (2 CPU limit) | 116.6 s | 103.3 s |
| Kafka CPU throttled time by end of retention (1 CPU limit) | 75.4 s | 93.6 s |
| Idle after seed: CPU PostgreSQL / Kafka / Connect / Spark | 0.01 / 2.97 / 1.99 / 0.00 % | 0.02 / 2.26 / 6.02 / 0.00 % |
| Idle after seed: memory | 114 / 466 / 375 / 14 MiB | 90 / 383 / 264 / 22 MiB |
| Intra-stack network after seed (Connect rx/tx) | 297 kB / 185 kB | 301 kB / 187 kB |

No container approached its memory limit. The highest was Spark, at 48 % of 3.25 GiB in r7 and 52 % in Cycle 01. Kafka's 1 CPU limit is the stack's most throttled resource in both architectures. It is a candidate for a measured limit review, not for a change in this cycle. Block I/O counters reset with the stream-phase restarts and are kept as raw data only.

## 7. Reliability and recovery (release set r7, functional assertions PASS)

| Scenario | Result |
| --- | --- |
| Kafka unavailable while PostgreSQL commits (backlog) | 4 changes delivered after Kafka restart. Commit-to-record 10,984–10,985 ms, which includes the outage window. No loss, no duplicate. |
| Connect worker crash (injected) | Task resumed from stored offsets. Offsets 33 → 34, 34 receipts / 32 unique events. |
| Spark crash before Delta commit | Version zero, no acknowledgement (no partial commit) |
| Spark crash after Delta commit | Replay deduplicated; Delta log bytes preserved |
| Competing writer | Denied, with no checkpoint written |
| Expired offsets (retention watermark 33 vs checkpoint 28) | Fails closed; Delta logs preserved |
| Invalid credentials / plaintext / ACL | PostgreSQL, Kafka SASL_SSL and Connect mTLS all reject |
| Graceful stop / warm start ×3 | 4.9–6.4 s stops; all ready in ≤ 38.7 s. IDs, slot, KRaft identity and Delta logs preserved. |
| Upgrade of copied Cycle 02 r3/r4 state to the release set | Healthy in 42 s. Debezium resumed with exactly one new record and no re-snapshot (record visible within 3 s). |

Not measured in this cycle (NOT TESTED): network partition between roles, sustained saturation beyond the bounded 1,000-offset micro-batch, and Delta storage exhaustion. Delta storage exhaustion has retained earlier evidence (issue register, P0 bounded tmpfs test); it was not repeated because the storage path is unchanged.

## 8. Not measured (NOT TESTED, with reason)

* PostgreSQL per-query and transaction latency: no representative query workload exists yet beyond the 28-row fixture.
* Spark shuffle read/write, spill and rows per second: the synthetic workload is too small (≤ 16,443 rows) for meaningful throughput. The Spark UI and event logs are not enabled in the runtime.
* Kafka consumer lag under sustained load and Delta commit latency per batch: these need a load generator beyond the certified fixture. They are planned for the first STEP that raises data volume.

## 9. Scalability inspection (unchanged by this cycle; verified in code)

| Limitation | Location | Relevance to Cycle 02 | Later remediation |
| --- | --- | --- | --- |
| Gold collects at most 10,001 Bronze rows to the driver and fails above 10,000 | `pipelines/gold/publish.py:37` | None. Same code and bounds in both images. | Replace with distributed aggregation before real-volume data |
| Great Expectations runs on a pandas data source | `pipelines/quality/silver.py` | None. The GX version is unchanged (1.19.0, numpy 2.2.6, pandas 2.3.3). | Spark-native validation when volume grows |
| Fixed `local[2]`, `shuffle.partitions=2` | Spark session factory | Matches the 2 CPU limit | Size from measured volume |
| Kafka micro-batch `maxOffsetsPerTrigger=1000` | Streaming source | Bounds memory | Keep; tune with measured lag |
| Full snapshot recomputation for Gold | Gold publish | None | Incremental MERGE once volume justifies |
| `coalesce(2)` without compaction; Delta small-file growth | Bronze/Gold writers | None | Scheduled OPTIMIZE when file counts are measured |
| Generator `MAX_BATCH=10_000` | `pipelines/generators/events.py` | None | Keep |

No new bottleneck was introduced by the split. No service, cache or database was added.

## 10. Verdict

* **Functional gate: PASS** for the release set (§7 and the audit).
* **Reliability gate: PASS** for the scenarios in §7, with the NOT TESTED items listed.
* **Performance gate: PARTIAL.** PERF-01 (Connect-segment CDC latency, +~270 ms median) and PERF-02 (Kafka cold start +6 s, n = 1 baseline) are open regressions. They need a fix or an owner-accepted justification under §5 of the standard. Security fixes are not rejected for this trade-off.
