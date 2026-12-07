# SEC-01 Cycle 03: performance and reliability baseline

**Status:** measured on 2026-12-07 under [Performance Standard V1.0](../../docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md).

**Performance gate: PARTIAL.**
* **PERF-01** (CDC latency) is diagnosed: the cause is Debezium's 500 ms poll cycle, not a JVM regression.
* **PERF-02** (Kafka cold start) is confirmed, and mostly fixed by moving the broker to JDK 17. A +2.0 s residual remains.
* One new observation, **PERF-03** (Connect memory peak), needs repeated runs.

Nothing here is waived. Every number cites its evidence under `docs/evidence/sec-01-cycle03-claude/` in the engineering checkout (unpublished).

## 1. Protocol

| Item | Value |
| --- | --- |
| Host | Windows 11 laptop, Docker Desktop VM with 16 vCPU and 7.6 GiB, WSL 2, cgroup v2. **Confounder:** two unrelated Compose projects of the owner (`tp_cdc`, 6 containers; `vestra`, 4 to 7 containers) ran throughout every Cycle 03 measurement. They were not touched. Interleaved designs (PERF-01, PERF-02) spread that load across arms; single-run phase timings (§5) do not. |
| Role limits (unchanged) | PostgreSQL 768 MiB / 1 CPU, Kafka 1 GiB / 1 CPU, Connect 1 GiB / 1 CPU, Spark 3.25 GiB / 2 CPU |
| Statistical unit | **The trial.** Samples inside one trial share a container start, JIT state and timer phase, so they are not independent. Arms are compared on per-trial medians, using an exact two-sided permutation test and a bootstrap 95 % interval. Pooled percentiles are descriptive only. |
| Randomisation | Arms interleave in seeded random blocks (PERF-01 seed 5, PERF-02 seed 7). Inserts are spaced 0.3–1.2 s apart, from a seeded draw. |
| Warm-up | PERF-01: 3 discarded inserts per trial. PERF-02 warm trials follow the arm's cold trials on the same volume. |
| Integrity | PERF-01: each record matched exactly once by tag; offsets monotonic; producer retries and errors counted. PERF-02: compose exit code and health log per trial. |

## 2. PERF-01: CDC source-to-Kafka latency

**Question from Cycle 02:** medians of 594 / 606 ms against 472 / 360 ms in Cycle 01. The difference sat between Debezium processing and the Kafka send. Is the cause the JDK (17 → 21)?

### 2.1 Controlled JDK experiment (`perf01/main`)

Design:
* Arm A: Connect r3, Temurin 21.0.12.1.
* Arm B: the same image with only `/opt/java/openjdk` replaced by Temurin 17.0.21.1. B's Config.User and entrypoint are identical to A's.
* PostgreSQL r6 and Kafka r3 stay fixed. Connect is force-recreated for every trial.
* 10 trials × 12 measured samples per arm, interleaved.

Integrity: 240/240 records unique and in insert order, 0 retries, 0 errors.

| Segment (ms) | A pooled p50 / p95 / p99 / max | B pooled p50 / p95 / p99 / max | A − B, median of trial medians | Exact p | Bootstrap 95 % |
| --- | --- | --- | --- | --- | --- |
| End to end (commit → Kafka CreateTime) | 386 / 632 / 668 / 702 | 357 / 592 / 634 / 656 | +32.0 | 0.296 | −29.0 … +117.5 |
| Commit → Debezium processing | 258 / 467 / 483 / 492 | 240 / 494 / 501 / 502 | +29.5 | 0.564 | −64.0 … +98.8 |
| Debezium processing → send | 139 / 214 / 239 / 499 | 104 / 174 / 199 / 208 | +37.0 | 0.073 | −10.5 … +81.0 |

Other counters:
* **Within-trial vs between-trial spread:** the within-trial SD (136–142 ms) dwarfs the between-trial SD (53–74 ms).
* **JMX (per trial):** `poll-batch-avg-time` ≈ 503 ms in both arms. Producer `request-latency-avg` 2.5–2.8 ms; `record-queue-time-avg` ≈ 5 ms. Queue remaining capacity 8192/8192.
* **CPU and network:** no CPU throttling during the measured window. GC counts are similar. TCP connect to Kafka takes 0.25 ms.

**Result: no detectable JDK effect.** The Cycle 02 design (2 runs per arm) could not have shown one either: its smallest attainable permutation p was 0.33.

### 2.2 Mechanism

Bytecode inspection (Debezium 3.7.1, `javap`):
* `ChangeEventQueue.poll()` waits up to `min(poll.interval.ms, 5000)`. It returns early only when the queue is full (8192).
* The PostgreSQL streaming source also sleeps `poll.interval.ms` when no message arrives.
* Latency is therefore the phase of a commit inside two ~500 ms timers. That gives roughly 0–1,000 ms, which matches the observed range (min 50, max 702).

### 2.3 Causal confirmation (`perf01/causal100`)

`poll.interval.ms = 100`, 5 trials × 12. Results:

| Measure | 100 ms setting | 500 ms (default) |
| --- | --- | --- |
| End to end p50 / p95 / max | 100 / 155 / 178 ms | 357–386 / 592–632 / 656–702 ms |
| Commit → processing p50 | 41.5 ms | 240–258 ms |
| Processing → send p50 | 44.5 ms | 139 ms (arm A) |
| `poll-batch-avg-time` | 101.75 ms | ≈ 503 ms |
| Connect CPU per trial | 933 ms | ≈ 809 ms (+15 % at 100 ms) |

**Not adopted:** changing the poll interval trades CPU for latency. No latency budget exists yet (standard §1.2), so this is an owner decision. Acks, delivery guarantees, TLS and producer settings were not changed.

### 2.4 Post-suite reproduction on the Cycle 03 candidates (`runs/c1-full`)

Two runs of 40 inserts each on the stack, right after the full functional suite:

| Run | Median | p95 | Max |
| --- | --- | --- | --- |
| Post-suite 1 | 428 ms | 643 ms | 777 ms |
| Post-suite 2 | 503.5 ms | 711 ms | 761 ms |

Both medians sit inside the band of whole-run medians already observed: Cycle 01 360/472 ms, Cycle 02 594/606 ms, this cycle's controlled arms 348–380 ms.

**Reading:** an n = 40 run median can move by about ±120 ms from timer phase alone. **PERF-01 is closed as "explained, no regression."** The latency level is set by `poll.interval.ms`, and a budget for it is pending (owner).

## 3. PERF-02: Kafka cold start

### 3.1 Interleaved trial (`perf02/interleaved`, seed 7)

Three arms, each in its own disposable project with PostgreSQL up:
* c01: the Cycle 01 rebuild image;
* c02: the Cycle 02 r3 Kafka image (JDK 21);
* c03j17: r3 with only the JVM swapped to Temurin 17.

Each arm got 6 cold trials (empty volume: KRaft format, topics and ACLs) and 6 warm trials (stop/start), in seeded random blocks.

| Cold, median [min–max] | c01 | c02 (JDK 21) | c03j17 (JDK 17) |
| --- | --- | --- | --- |
| Broker started (s) | 9.5 [9.0–11.6] | 11.2 [10.6–13.4] | 10.2 [9.6–12.5] |
| Service ready: topics and ACLs (s) | 38.2 [37.7–47.1] | 44.5 [44.1–50.5] | 40.3 [38.5–42.9] |
| Container CPU used (s) | 36.2 [35.6–43.6] | 43.0 [42.7–49.7] | 38.6 [36.8–41.2] |
| `compose up --wait` (s) | 44.5 | 50.9 | 44.9 |

| Warm, median | c01 | c02 | c03j17 |
| --- | --- | --- | --- |
| Broker started (s) | 6.5 | 7.7 | 7.0 |
| Service ready (s) | 8.3 | 9.1 | 8.7 |
| CPU used (s) | 9.4 | 11.1 | 10.2 |

Exact permutation tests on trial medians (n = 6 + 6):
* **Cold service-ready:** c02 − c01 = **+6.27 s (p = 0.041)**; c02 − c03j17 = **+4.24 s (p = 0.013)**; c03j17 − c01 = +2.03 s (p = 0.115).
* **Warm:** every pairwise difference has p = 0.013 (c02 − c01 +0.83 s, c02 − c03j17 +0.42 s).

### 3.2 Mechanism (`perf02/jvm`)

Kafka provisioning starts about 15 CLI JVMs (topic list probes, 5 topic creations, 7 ACL additions) under the 1-CPU limit, alongside the starting broker.

JVM start-up microbenchmark, `kafka-topics.sh --version`, 1 CPU, bridge network, n = 8 per arm, interleaved:

| Arm | Wall median | CPU median |
| --- | --- | --- |
| JDK 21 Alpine | 1,674.5 ms | 1,406.5 ms |
| JDK 17 Alpine | 1,429.5 ms | 1,186.5 ms |
| JDK 17 Debian (Cycle 01) | 1,428.5 ms | 1,166.0 ms |

So JDK 21 costs about +245 ms wall and +220 ms CPU per CLI JVM, about 17 %. Alpine vs Debian makes no difference.

A first run with `--network none` showed +9.8 s per CLI on Alpine. That is an artefact: the container hostname is missing from `/etc/hosts`, and the musl resolver then waits on DNS. It is kept as evidence and is not used.

### 3.3 Correction and residual

* **Change:** the Kafka role now runs Temurin 17.0.21.1 JRE (`eclipse-temurin:17-jre-alpine@sha256:2b4113ae…`). Connect stays on JDK 21, because PERF-01 showed no JDK effect. Health checks, CPU limits and provisioning logic are unchanged.
* **On the candidate stack:** cold start to healthy for Kafka is **44.4 s**, against Cycle 01 43.9 s and Cycle 02 49.6–50.2 s.
* **Image size:** the Kafka image shrinks from 577 MB to 548 MB.
* **Residual, open:** +2.0 s (not significant, p = 0.115). It is not attributed.

### 3.4 Superseded measurement

The first PERF-02 run executed the arms one after the other (all c01 trials, then all c02). c02 cold readiness came out at 60–167 s, with container CPU of 59–162 s. These values did not reproduce under interleaving, and the owner's other projects were active at the time. That run is kept, but it is **not** a valid estimate.

## 4. Reliability (Cycle 03 candidates, `runs/c1-full`, `ca-rotation`)

| Test | Result |
| --- | --- |
| Connect crash before and after commit; Kafka/Connect restart; competing writer; replay deduplication | PASS: version zero on pre-commit crash, no acknowledgement; 34 receipts / 32 unique events; replay preserved Delta log bytes |
| Expired offsets (retention gap) | PASS: watermark 33 vs checkpoint 28, failed closed, logs preserved |
| Graceful stop (3 samples) | 6.1 / 6.6 / 6.4 s, within the 45 s grace |
| Warm restart, all four roles ready | 38.3 / 39.5 / 38.3 s (Cycle 02: 38.1–38.7 s) |
| Offset resume after CA rotation and collation migration (copy) | PASS: exactly one new record and one new Bronze commit; a second run adds none |
| Rollback from backup set to the previous image | PASS: identity, legacy trust and CDC resume |
| Network partition between roles; sustained backpressure and drain rate; producer retry storms | **NOT TESTED** this cycle |

## 5. Suite phases and resources (single run, confounded host)

| Phase (s) | Cycle 01 | Cycle 02 r7 | Cycle 03 c1 |
| --- | --- | --- | --- |
| Bootstrap PostgreSQL + Kafka | 50.4 | 56.9 | **51.1** |
| Seed + cold Connect/Spark | 27.8 | 28.3 | 28.7 |
| Security | n/a | 7.9 | 8.2 |
| Stream | 126.2 | 131.9 | 136.4 |
| Gold | 122.0 | 115.8 | 124.3 |
| Retention | 15.6 | 17.9 | 17.7 |
| Frozen benchmark | 30.8 | 30.8 | 33.4 |
| Lifecycle | 48.3 | 48.6 | **60.8** |

Other single-run readings:
* **Forecast job:** cold 13.89 / 13.91 / 14.10 s and warm 1.80 / 2.11 / 2.07 s (Cycle 02: 12.88 / 2.06). Run ID `ce12a62d…` and all four hashes are identical.
* **Cold start to healthy:** PostgreSQL 35.5 s, Kafka 44.4 s, Connect 21.5 s, Spark 5.2 s.
* **Lifecycle +12 s** and the smaller phase rises are n = 1 on a shared host. They are not attributed. Re-measure them on a quiet host before treating them as regressions.

| `memory.peak` | Cycle 01 | Cycle 02 r6 / r7 | Cycle 03 c1 | Share of limit |
| --- | --- | --- | --- | --- |
| PostgreSQL | 267 MiB | 148 / 137 MiB | 198 MiB | 26 % |
| Kafka | 711 MiB | 672 / 657 MiB | 692 MiB | 68 % |
| Connect | 513 MiB | 437 / 449 MiB | **617 MiB** | 60 % |
| Spark | 1,740 MiB | 1,475 / 1,584 MiB | 1,661 MiB | 50 % |

**PERF-03 (new, open):** Connect peaked 170 MiB above Cycle 02 in one run. The Connect image differs only by rebuilt Alpine packages (fail-closed apk) and layer order; the JVM and Debezium are unchanged. `memory.peak` includes page cache. The cause is not isolated. Next step: 3+ runs that record anonymous vs file memory (`memory.stat`).

## 6. Images

| Role | Image ID | Size | JVM |
| --- | --- | --- | --- |
| PostgreSQL | `493af144…` | 726 MB | — |
| Kafka | `8b3601a6…` | 548 MB (r3: 577 MB) | Temurin 17.0.21.1 JRE |
| Connect | `52fe12a1…` | 599 MB | Temurin 21.0.12.1 |
| Spark | `ffb9ab66…` | 1.95 GB | Temurin 17.0.21 |

## 7. Scalability issues kept as known (not addressed in this cycle)

* Gold `take(10001)` driver-side bound (matrix F1).
* Single-partition topics, single Connect task, and `maxOffsetsPerTrigger = 1000`.
* Kafka is the most CPU-throttled role at 1 CPU: 44–50 s of throttled time per cold start on JDK 17 (c03j17), and 54–60 s on JDK 21.
* No representative query workload (A3).
* The Spark batch, shuffle and spill profile is not measured (J2).
