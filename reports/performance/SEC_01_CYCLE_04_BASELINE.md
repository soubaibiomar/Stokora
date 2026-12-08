# SEC-01 Cycle 04: performance and reliability baseline

**Status:** measured on 2026-12-07/08 under [Performance Standard V1.0](../../docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md). Evidence lives under `docs/evidence/sec-01-cycle04-claude/` in the engineering checkout (unpublished).

Each result is labelled:
* **fresh** — produced in this cycle;
* **re-analysed** — Cycle 03 raw data, recomputed with no new measurement;
* **retained** — not repeated;
* **hypothesis** — not verified.

Host conditions are unchanged from Cycle 03: the Docker VM has 16 vCPU and 7.6 GiB. The owner's unrelated projects `tp_cdc` and `vestra` ran throughout and were not stopped, which is a confounder for single-run timings.

**Summary:** PERF-01 policy retained (no equivalence claim); PERF-02 closed (fixed); PERF-03 root cause identified (page cache, no leak); one resilience defect found and fixed (Bronze drain vs PID limit); one open availability issue (≈ 5 min Connect stall after a network partition, no data loss). Performance verdict: **CONDITIONAL PASS** — no numeric budget exists until the owner sets one.

## 1. PERF-01: CDC latency, polling policy retained

**Decision (owner, Cycle 04 brief):** Debezium keeps `poll.interval.ms = 500` (the default). The 100 ms setting is not adopted.
* **Measured trade-off (Cycle 03, retained):** at 100 ms, end-to-end p50 fell from 357–386 ms to 100 ms, and Connect CPU per trial rose by about 15 % (933 vs ~809 ms).
* **Unchanged:** acks, delivery guarantees, TLS and producer settings.
* **No latency SLO** is introduced.

**How to read the Cycle 01 → Cycle 02 difference:**
* Run medians moved from 360/472 ms (Cycle 01) to 594/606 ms (Cycle 02).
* The controlled Cycle 03 experiment then found end-to-end medians of 357 to 386 ms on both JDKs. The difference of trial medians was +32 ms (bootstrap 95 % interval −29 to +117.5 ms, exact p = 0.296).
* Latency is set by the phase of each commit inside two ~500 ms timers, which spreads single samples over about 0–1,000 ms. That makes the earlier run-to-run difference **consistent with polling-phase variance**.
* This is **not a claim of statistical equivalence**. A non-significant test does not prove the absence of a difference. Any effect smaller than about 100 ms could not have been resolved with 10 + 10 trials.

## 2. PERF-02: Kafka cold-start residual (re-analysed, no new measurement)

**Statistic definitions** (Cycle 03 interleaved trial: arms c01, c02, c03j17; 6 cold + 6 warm trials per arm; `perf02/interleaved/trials.jsonl`):

| Metric | Definition |
| --- | --- |
| `listener_open` | First successful TCP connect to the broker listener: Kafka protocol reachability |
| `broker_started` | Kafka's "Kafka Server started" log line |
| `service_ready` | `/run/stokora-ready` written: topics and ACLs provisioned |
| `first_healthy` | First passing Docker health probe. The 10 s interval quantises detection. |
| `compose_wait` | Wall time of `compose up --wait kafka`: the operator-visible readiness |

**Reconciliation of the Cycle 03 figures:**
* **"44.4 s vs 43.9 s" compares unlike things.** 44.4 s is a single in-suite reading of health-detected readiness for the candidate. 43.9 s is the Cycle 01 baseline figure, which matches the c01 arm's `first_healthy` median (43.89 s). Both are health-probe quantised.
* **"+2.0 s residual"** is a different statistic: the difference of `service_ready` medians, c03j17 − c01 (40.25 vs 38.22 s, n = 6 + 6).

c03j17 − c01, cold start (exact two-sided permutation on medians; percentile bootstrap, seed 11, 20,000 resamples; `perf02/reanalysis.txt`):

| Metric | c01 median (s) | c03j17 median (s) | Difference (s) | Hodges–Lehmann (s) | Exact p | Bootstrap 95 % (s) |
| --- | --- | --- | --- | --- | --- | --- |
| Protocol reachable (`listener_open`) | 9.57 | 10.28 | +0.70 | +0.64 | 0.065 | −0.44 … +1.94 |
| Topics and ACLs ready (`service_ready`) | 38.22 | 40.25 | +2.03 | +1.89 | 0.115 | −2.79 … +3.80 |
| Health detected (`first_healthy`) | 43.89 | 44.29 | +0.40 | +0.39 | 0.041 | −3.18 … +0.95 |
| Operator-visible (`compose_wait`) | 44.46 | 44.89 | +0.43 | +0.43 | 0.203 | −3.39 … +0.95 |
| Container CPU used | 36.22 | 38.59 | +2.37 | +2.10 | 0.054 | −1.81 … +4.03 |

Warm restarts show a small, consistent shift: service ready +0.41 s (exact p = 0.013), operator-visible +0.45 s.

For scale, JDK 21 (c02) against c01 showed cold service-ready +6.27 s (p = 0.041, bootstrap 95 % +1.51 to +9.41 s). That regression is the one Cycle 03 fixed.

**Why provisioning moves by 2 s but readiness by 0.4 s:** provisioning finishes inside a 10 s health-probe interval, so most of the gap is absorbed before the next probe.

**Arm composition (fresh check):**
* c01 = Kafka 4.3.2 on Temurin 17.0.21, Debian 12, glibc.
* c03j17 = Kafka 4.3.2 on Temurin 17.0.21.1, Alpine 3.24, musl.

The remaining cold difference is therefore not the Kafka version and not the JDK major. A musl/base effect or a JDK patch-build effect is a **hypothesis**, not tested. The Cycle 03 CLI microbenchmark found no Alpine/Debian difference for a single JVM start.

**Decision criterion and verdict:**
* No new trials were run, because more trials could not change an operational decision. The upper 95 % bound of the operator-visible difference is +0.95 s, which is below one health-probe interval (10 s) and below the c01 arm's own interquartile range (2.05 s).
* **PERF-02: CLOSED (fixed).** The JDK 21 regression is removed; the operator-visible residual is ≤ 1 s at the upper bound.
* The provisioning-level difference (+2.0 s, interval includes 0) and the warm +0.4 s are **recorded, not attributed and not hidden**.

## 3. PERF-03: Connect memory 437–449 → 617 MiB (fresh)

**Protocol** (`perf03/perf03.py`, `perf03/analyze.py`, `perf03/analysis.{txt,json}`):
* Two arms with the same JVM (Temurin 21.0.12.1, Alpine): r3 = Cycle 02 Connect, c1 = Cycle 03 Connect. PostgreSQL, Kafka and Spark are fixed (Cycle 03 c1). 3 trials per arm, block-randomised order (seed 20261207), each on a fresh disposable project.
* Identical workload per trial: 28-row seed, Connect start + 60 s, W1 = 2,000 inserts (20 × 100, 2 s apart) + 60 s idle, W2 identical + 60 s idle, graceful stop. Every trial ended at Kafka offset 4,028 (28 + 4,000).
* cgroup `memory.current`, `memory.peak` and `memory.stat` sampled every 0.5 s (491–492 samples per trial). JVM: NMT summary printed at exit (the JRE images ship no `jcmd`) and a JFR recording (heap from `jdk.GCHeapSummary`). Both arms carry the same diagnostic overhead (NMT ≈ 3.6 MiB, JFR "Tracing" ≈ 15.7 MiB).

**Results (MiB; levels are medians of the last 10 s of each window):**

| Trial | Peak | Startup max anon / file | W1-idle anon / file | W2-idle anon / file | W2 − W1 anon | NMT committed at exit / heap | JFR heap after last GC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| c1-1 | 395.4 | 375.4 / 3.0 | 329.6 / 3.8 | 332.5 / 4.2 | +2.9 | 328.8 / 140.0 | 41.1 |
| c1-2 | 365.7 | 352.0 / 1.9 | 248.1 / 2.7 | 250.7 / 3.4 | +2.6 | 249.1 / 64.0 | 34.2 |
| c1-3 | 426.9 | 415.9 / 2.2 | 317.1 / 2.9 | 319.1 / 3.3 | +2.0 | 322.4 / 130.0 | 39.8 |
| **r3-1** | **554.1** | 370.7 / **167.7** | 323.6 / 168.1 | 326.8 / 168.4 | +3.2 | 330.9 / 137.0 | 41.1 |
| r3-2 | 368.8 | 359.9 / 1.7 | 290.9 / 2.1 | 294.2 / 2.5 | +3.3 | 297.3 / 107.0 | 38.0 |
| r3-3 | 414.7 | 400.4 / 1.6 | 345.3 / 2.2 | 349.6 / 2.8 | +4.3 | 341.4 / 144.0 | 41.3 |

**Decomposition:**
* **Heap:** `-Xmx256m` (`KAFKA_HEAP_OPTS` in `service.py`). JFR shows the heap used reaching the 256 MiB ceiling during start-up in every trial and falling to 34–41 MiB after GC. Committed heap at exit varies 64–144 MiB with G1 sizing; this alone explains most of the 250–350 MiB spread of idle anon between trials.
* **Non-heap (NMT at exit, all trials):** Metaspace 57.0–57.1, GC structures 37.0–38.7, Code cache 25.6–30.6, Symbols 19.4–19.5, Class 9.0–9.3, Shared class space ≈ 11.7, Thread 1.3 (stacks), Other (direct buffers) ≤ 0.1. Kernel memory 4.0–5.2, kernel stacks 0.9, sockets 0.0. These are identical between arms.
* **Anon peak** (heap expansion + class loading + JIT, 8–18 s after start): 352–416 MiB in both arms. Release after start-up is visible (−50 to −110 MiB by the end of the start-up window).
* **Retention/leak check:** W2-idle anon exceeds W1-idle anon by only 2.0–4.3 MiB after 2,000 more changes, in both arms. Heap after GC is flat (34–41 MiB). **No leak is indicated** at this workload size.
* **Page cache:** in five trials the cgroup's `file` stays at 1.6–4.2 MiB. In **r3-1**, the first read of the r3 image layers since earlier work, `file` reaches 167.7 MiB (92.3 MiB file-mapped JARs, 94.4 MiB inactive), lifting the peak to 554 MiB. Anon in r3-1 was normal (370.7 MiB).

**Cause of the 617 MiB reading (Cycle 03) and 571 MiB (Cycle 04 u2 run):** first-read **page cache charged to the Connect cgroup**, not heap, native or leak. Across the seven full-suite runs with a resource probe, Connect's after-seed `memory.peak` tracks its block-device reads (Pearson r = 0.971; peak ≈ 373 MiB + 1.17 × MiB read): Cycle 03 c1 208.5 MB read → 617.3 MiB; Cycle 04 u2 run 204.4 MB → 570.7 MiB; Cycle 04 final run (same Connect c1 image, now cached) 3.2 MB → 366.7 MiB. The r3-1 trial reproduces the effect in a controlled run.
* **Limitation:** no controlled cache drop was performed. It would flush the page cache of the whole Docker VM, shared with the owner's unrelated projects. The cold condition here is natural (first use of an image), not induced.
* **Verdict: PERF-03 root cause identified; no defect to fix.** The memory limit (1 GiB) and JVM options are unchanged, as no evidence supports changing them. Page cache is reclaimable under cgroup pressure; the operational limit to watch is anon ≤ ~420 MiB peak for this workload. Larger workloads were not measured.

## 4. Resilience: partition, outages, sustained load, backlog (fresh)

**Protocol** (`resilience/resilience.py`, disposable projects `stokora-c04r*`, synthetic rows only, release set u2 / c1 / c1 / Spark s1 unless stated):
* Each scenario starts from a fresh stack, the 28-row seed and a caught-up Bronze checkpoint.
* Sustained CDC workload: 50 unique rows every 0.5 s for 180 s (offered ≈ 85 rows/s; ~15,300 rows).
* Fault injected at t = 40 s for 60 s: Connect removed from the data network (partition), Kafka stopped, or PostgreSQL stopped. The control run injects nothing.
* Then: wait for Kafka to hold every offered row; Bronze drain (`consume_cdc --once`, `maxOffsetsPerTrigger = 1000`); second run for idempotence; full Bronze audit against the source table.
* Backlog: Bronze stopped while 20,000 rows accumulate, then one drain.

| Scenario | Offered rows (rejected batches) | Kafka caught up after workload end | Connect log: retry / error / disconnect lines | Source duplicates in Kafka | DB rows = Bronze distinct | Missing | Peak MiB Connect / Kafka / Spark |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R0 control (no fault) | 15,400 (0) | 0.6 s | 0 / 0 / 0 | 0 | 15,400 = 15,400 | 0 | 379 / 649 / 1,439 |
| R1 partition, run 1 | 15,250 (0) | **231.5 s** | 24 / 6 / 200 | 0 | 15,250 = 15,250 | 0 | 375 / 669 / 1,462 |
| R1 partition, run 2 (with logs) | 15,400 (0) | **231.8 s** | 24 / 6 / 201 | 0 | 15,400 = 15,400 | 0 | 361 / 670 / 1,537 |
| R2 Kafka down 60 s | 15,300 (0) | 0.6 s | 22 / 6 / 369 | **50** (at-least-once re-send) | 15,300 = 15,300 | 0 | 380 / 579 / 1,317 |
| R3 PostgreSQL down 60 s | 8,200 (**140**: inserts refused at the source) | 0.7 s | 20 / 1 / 6 | 0 | 8,200 = 8,200 | 0 | 432 / 618 / 1,424 |

In every scenario: no missing and no unexpected event; Bronze receipts equal Kafka records (duplicates keep their receipt, the event is stored once); Delta versions contiguous; the idempotence run adds nothing once the backlog is drained.

**R1 partition — slow recovery, root cause identified (not fixed this cycle).** Timeline from the Connect log (`out2/partition/connect.log`): the network returns at 00:00:57; the worker rejoins and restarts the task at 00:01:05; at 00:01:48 Debezium fails on its stale replication connection (`PSQLException: This statement has been closed`) and the task stops streaming; the next rebalance starts it again at **00:06:05, exactly 5 min later**, which equals Kafka Connect's default `scheduled.rebalance.max.delay.ms` (300,000 ms; not set in the STOKORA worker configuration). The task then drained ~12,000 records in about 3 s. The connector state reported `RUNNING` throughout, so the status endpoint did not reveal the stall. Recovery after restore: 311.4 / 311.9 s (two runs). **No loss or duplicate.** Candidate remediations (owner/next cycle; each needs a new Connect candidate and re-qualification): lower `scheduled.rebalance.max.delay.ms` for this single-worker cluster, and/or monitor task progress rather than state. A latency/RTO budget remains an owner decision.

**Defect found and fixed: Bronze drain exhausted the Spark container's PID limit.** With s1, every drain larger than 8 micro-batches failed with `pthread_create failed (EAGAIN)` at the 9th batch (control, partition, Kafka-down, PostgreSQL-down and backlog runs alike). Checkpoint and Delta stayed consistent: committed batches were kept, a re-run resumed from the checkpoint, and nothing was lost or duplicated, but a single run could not clear a backlog above ~8,000 records. In the backlog scenario, 4,000 of 20,000 rows were still undrained after two runs (they remained in Kafka beyond committed offset 16,028; not lost).
* Diagnosis (`resilience/diag_threads.py`, threads listed with `docker top` from outside the container's PID cgroup; a first attempt that sampled from inside the container perturbed the measurement and was discarded, `out-diag-run1-sampler-perturbed/`): at failure the driver JVM held 482 threads (`pids.current` 492 of 512). Growth by pool: `block-manager-storage-async` +100, `block-manager-ask` +100, `broadcast-exchange` +96, `ResultQueryStageExecution` +56, `shuffle-exchange` +40, `QueryStageCreator` +16. These are Spark's cached pools; their defaults (128, 1024, 1024 for the SQL ones) exceed the container's `pids_limit: 512` once consecutive micro-batches keep them busy.
* Fix (s2): static caps `spark.sql.broadcastExchange.maxThreadThreshold`, `spark.sql.shuffleExchange.maxThreadThreshold`, `spark.sql.resultQueryStage.maxThreadThreshold` = 16 in the CDC consumer session only (names verified in the Spark 4.0.5 `StaticSQLConf`). The container limit (512) and JVM settings are unchanged.
* Verification: 12,000-row drain completes in one run (13 batches) with peak 346 threads, each capped pool at 16 (`out-s2-diag/`); 20,000-row backlog drains in **one run: 20 batches, 54.6 s, 366 rows/s**, 0 missing, idempotent re-run commits nothing, Delta versions 0–21 contiguous (`out-s2/`). (The s1 log's "611.6 rows/s" divided all 20,000 rows by a run that committed only 8,000; the correct s1 rate is ≈ 245 rows/s for the part it drained.)

**Retry storms:** retry lines stay bounded (20–24 per scenario); no error amplification was seen. **Backpressure:** Kafka buffered 60 s of changes during the broker outage and the source never blocked; PostgreSQL refusals during its outage were visible to the writer (140 rejected batches) rather than silently dropped.

**Not tested:** multi-hour soak, disk-full, clock skew, partition of Spark from Kafka during a drain, real-volume data.

## 5. Scalability backlog (retained, unchanged)

Gold driver collection (`take(10001)`, fails above 10,000 rows); pandas-based data-quality checks; fixed `local[2]` parallelism and 2 shuffle partitions; full recomputation of Gold; Delta small-file growth (one commit per micro-batch, no compaction); bounded Kafka micro-batches of 1,000 records. None was changed in this cycle; the new measured drain rate (366 rows/s on one Spark core pair) is the first data point for sizing.

## 6. Image and run-level measurements (fresh)

| Measure | Cycle 03 c1 | Cycle 04 final (u2 / c1 / c1 / s2) |
| --- | --- | --- |
| PostgreSQL image | 726 MB | 436 MB (UBI 10 + PGDG) |
| Spark image | 1,952 MB | 1,921 MB |
| Suite cold bootstrap PostgreSQL + Kafka | 51.1 s | 50.8 s (u2 runs: 51.0 / 52.6 / 50.8 s) |
| Graceful stops | 6.1 / 6.6 / 6.4 s | 6.1 / 5.5 / 5.5 s |
| Warm restart to all healthy | 38.3 / 39.5 / 38.3 s | 39.1 / 39.1 / 39.2 s |
| PostgreSQL idle memory (after seed) | — | 66.7–67.9 MiB of 768 MiB |

Single runs on a shared host; not trial-level evidence (§1–2 rules apply).
