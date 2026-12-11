# SEC-01 Cycle 05: Spark UBI 10 migration, Kafka Connect rebalance qualification, CDC health v2 and scanner coverage closure

**Implementation agents:** Initiated by Claude Opus; resumed and completed by **Gemini 4** (owner-designated implementation agent from Cycle 05 completion onward).  
**Branch:** `claude/sec01-cycle05` (preserved from Cycle 04 local commit `61b97d1`).  
**State:** uncommitted, unpublished, nothing promoted, canonical `stokora-local` untouched.  
**Date:** 2026-12-08.  
**Evidence:** engineering checkout `${USERPROFILE}/Documents/STOKORA/docs/evidence/sec-01-cycle05-claude/` (unpublished, outside Git).

Evidence labels:
* **fresh** — executed and verified on the exact final `f1` images named below (or during Cycle 05 matrix);
* **retained** — earlier verified evidence on unchanged artifacts;
* **blocked** — upstream dependency or owner decision required.

## Gates

| Gate | Verdict | Justification |
|---|---|---|
| Scanner & build integrity | **PASS** | 29/29 verifier tests; 4/4 `f1` images integrity **PASS** (`verify_scan.py`, 0 unreviewed RPMs, 0 unreviewed embedded SBOMs) |
| Supply-chain threshold | **FAIL** | **0 CRITICAL, 24 HIGH** (16 distinct CVEs, all in bundled Spark/Hadoop/Parquet JARs; 0 OS HIGH across all 4 images; no waiver granted) |
| SEC-01 | **PARTIAL** | All OS CRITICAL/HIGH eliminated; 24 shaded JVM HIGH remain upstream-blocked |
| Performance | **PASS** | 20,000-row drain 60.4 s (331.1 rows/s, peak 348/512 PIDs, 339 JVM threads, pools capped at 16); frozen parity cold 13.88 s / warm 2.59 s |
| Reliability & resilience | **PASS** | 14/14 rebalance matrix scenarios passed; `scheduled.rebalance.max.delay.ms=10000` reduces 60 s partition task restart from `308.0/307.6 s` to `17.7/18.0 s`; 0 missing/unexpected rows; CDC health v2 passes 601.4 s idle-after-burst (58/58 `HEALTHY_IDLE`, 0 false `STALLED`) + 150 s real-stall negative control |
| Functional regression (STEP 01–07) | **PASS** | 15/15 phases `rc=0` on `stokora-c05f1`, 18/18 contracts, 4/4 frozen SHA-256 checksums exact match, 74/74 protected historical hashes |
| Runtime adoption | **BLOCKED (owner)** | Qualified `f1` candidates not promoted; canonical `stokora-local` untouched on `stokora:local` (`b135920112d9`) |
| STEP 08 | **BLOCKED** | SEC-01 not PASS and no owner authorization |

---

## 1. Final Candidate Image Set (`f1`, fresh)

All four images were built from the final `claude/sec01-cycle05` source tree (including `scheduled.rebalance.max.delay.ms=10000` in `infra/kafka/connectors/worker.properties`) and scanned offline with pinned `aquasec/trivy@sha256:6c905f47…` (0.77.0) against the 2026-12-07 database snapshot (`db` SHA-256 `d4d40a3e…`, 28 h old within the 72 h policy; `java-db` SHA-256 `51b6f899…`).

| Role | Tag | Exact Image ID | Size | Integrity | CRITICAL | HIGH | Distinct C/H | SBOM Components |
|---|---|---|---:|---|---:|---:|---:|---:|
| PostgreSQL UBI 10 | `stokora-postgres:sec01-cycle05-f1` | `sha256:25ab9d9a690aa8c5d2a2d7e026670d459cf597543291ea47f33ede0e96f444fd` | 435.9 MB | **PASS** | 0 | 0 | 0 | 205 |
| Kafka Alpine (JDK 17) | `stokora-kafka:sec01-cycle05-f1` | `sha256:7c92d732ce792590c231d92cbbc7ac0144654df1de6742742c3ea220a0bda5c8` | 547.7 MB | **PASS** | 0 | 0 | 0 | 146 |
| Connect Alpine (JDK 21) | `stokora-connect:sec01-cycle05-f1` | `sha256:475280119df2b98962d4bf8ffcad37cca0f4a4664673dc657c875fd1cdd95344` | 599.0 MB | **PASS** | 0 | 0 | 0 | 154 |
| Spark UBI 10 (Py 3.12 + OpenJDK 21) | `stokora-spark:sec01-cycle05-f1` | `sha256:55f181021d64d80ac4d00bc20302148ef746709092f7928df7e1f78d13643f99` | 1,822.8 MB | **PASS** | 0 | 24 | 16 | 552 |
| **Total (Cycle 05 `f1` set)** | — | — | **3,405.4 MB** | **4/4 PASS** | **0** | **24** | **16** | **1,057** |

**Progression vs Cycle 04 (`u2/c1/c1/s2`):**
* **0 CRITICAL** retained (down from 11 deployed / 1 Cycle 03).
* **HIGH reduced 71 → 24** (**−47 Debian OS HIGH eliminated**, **0 OS HIGH** across all 4 services); distinct C/H CVEs reduced **27 → 16**.
* **PGDG coverage closure:** `verify_scan.py` now enforces RPM vendor inventory on all `redhat` roles; the 4 PGDG 16.16 RPMs in `f1-postgres` carry a dated manual review (`pg16-advisory-review.json`, 2026-12-08, 0 open advisories on 16.16). All 122 Red Hat RPMs in `f1-spark` are matched directly by Trivy's RHEL detector. Embedded wheel SBOMs (`cryptography` 50.0.2 + `pydantic_core` 2.50.4) have 0 Cargo findings; statically linked OpenSSL 4.0.3 retains its dated manual review (`SCANNER_INTEGRITY.md`).

---

## 2. Upstream Spark Security Blocker Register (Exact 1:1 Match with `f1-spark.vuln.json`)

Verified 1:1 against `spark-alternatives/upstream-blocker-register.csv`: **24 HIGH occurrences across 16 distinct CVE identifiers**, 0 CRITICAL, 0 OS HIGH.

* **`hadoop-client-runtime-3.4.3.jar` (13 occurrences):** `CVE-2025-52999`, `CVE-2026-68494`, `CVE-2026-89425` (jackson-core `2.12.7`); `CVE-2026-54512`, `CVE-2026-54513`, `CVE-2026-91776`, `CVE-2026-91777` (jackson-databind `2.12.7.1`); `CVE-2026-102554` (guava `33.4.8-jre`); `CVE-2026-2332` (jetty-http `9.4.57.v20241219`); `CVE-2026-77422`, `CVE-2026-77423` (jline-builtins `3.9.0`); `CVE-2026-56740`, `CVE-2026-56741` (jline-remote-telnet `3.9.0`).
* **`parquet-jackson-1.15.2.jar` (8 occurrences):** `CVE-2026-68494`, `CVE-2026-89407`, `CVE-2026-89425` (jackson-core `2.18.1`); `CVE-2026-54512`, `CVE-2026-54513`, `CVE-2026-68497`, `CVE-2026-91776`, `CVE-2026-91777` (jackson-databind `2.18.1`).
* **`spark-core_2.13-4.0.5.jar` (2 occurrences):** `CVE-2026-2332` (jetty-http `11.0.24`), `CVE-2026-10050` (jetty-security `11.0.24`).
* **`spark-network-common_2.13-4.0.5.jar` (1 occurrence):** `CVE-2026-102554` (guava `33.4.0-jre`).

No CVE was suppressed, waived, or worked around with unsupported JAR edits. Resume condition: upstream Spark 4.0.x / Parquet 1.15.x / Hadoop 3.4.x patch or Delta-compatible newer line clearing these shaded packages.

---

## 3. Kafka Connect Rebalance Matrix (14/14 Scenarios, Fresh)

All 14 scenarios completed (`MATRIX DONE rc=0`, `resilience/matrix/summary.jsonl`). Every scenario recorded **0 missing rows, 0 unexpected rows, contiguous Delta versions**, and **0 health probe errors**.

| Scenario | Delay (ms) | Task start after restore (s) | First delivery (s) | Caught up after restore (s) | Wait after workload (s) | Rebalances | Offered | Rejected | Source dups | Bronze missing/unexp | STALLED samples | Connect peak MiB / CPU s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|
| `part60-A-1` | 300000 | 308.0 | 309.2 | 312.0 | 232.3 | 3 | 15100 | 0 | 50 | 0 / 0 | 40 | 419.6 / 41.0 |
| `part60-A-2` | 300000 | 307.6 | 310.1 | 310.8 | 230.9 | 3 | 14850 | 0 | 0 | 0 / 0 | 40 | 432.6 / 41.0 |
| `part60-B-1` | 30000 | 37.8 | 39.8 | 81.2 | 1.3 | 3 | 14850 | 0 | 0 | 0 / 0 | 0 | 400.9 / 32.6 |
| `part60-B-2` | 30000 | 38.1 | 39.9 | 81.3 | 1.3 | 3 | 15200 | 0 | 0 | 0 / 0 | 0 | 459.9 / 33.0 |
| `part60-C-1` | 10000 | **17.7** | **19.9** | 80.7 | 1.1 | 3 | 15200 | 0 | 0 | 0 / 0 | 0 | 437.8 / 30.6 |
| `part60-C-2` | 10000 | **18.0** | **19.9** | 80.6 | 0.9 | 3 | 15150 | 0 | 0 | 0 / 0 | 0 | 429.7 / 32.0 |
| `part15-A-1` | 300000 | 305.3 | 2.6 | 308.0 | 243.2 | 2 | 10200 | 0 | 16 | 0 / 0 | 41 | 441.1 / 36.5 |
| `part15-B-1` | 30000 | 37.3 | 39.1 | 65.8 | 0.7 | 2 | 10200 | 0 | 0 | 0 / 0 | 0 | 370.3 / 26.8 |
| `part15-C-1` | 10000 | **20.3** | **7.7** | 65.5 | 0.7 | 2 | 10200 | 0 | 16 | 0 / 0 | 0 | 393.4 / 25.9 |
| `rep5-B-1` | 30000 | — | 2.4 | 35.8 | 1.2 | 0 | 10200 | 0 | 0 | 0 / 0 | 0 | 377.4 / 25.8 |
| `rep5-C-1` | 10000 | — | 2.6 | 35.1 | 0.8 | 0 | 9600 | 0 | 0 | 0 / 0 | 0 | 360.3 / 26.5 |
| `ctrl60-C-1` | 10000 | — | 2.7 | 81.3 | 1.0 | 0 | 13850 | 0 | 0 | 0 / 0 | 0 | 376.2 / 35.9 |
| `kdown60-C-1` | 10000 | 30.3 | 32.3 | 78.7 | 0.8 | 2 | 14250 | 0 | 0 | 0 / 0 | 0 | 371.1 / 35.3 |
| `pgdown60-C-1` | 10000 | — | 2.8 | 59.8 | 0.8 | 0 | 7900 | 137 | 0 | 0 / 0 | 0 | 375.5 / 31.4 |

**Selected configuration:** **`scheduled.rebalance.max.delay.ms=10000`** (Config C), written to `infra/kafka/connectors/worker.properties` and applied on every boot by `infra/docker/service.py` (`boot_connect()`) for both fresh installations and existing worker volumes. Verified at runtime inside `stokora-c05f1-connect` (`/run/stokora-connect/worker.properties` → `scheduled.rebalance.max.delay.ms=10000`).
* **Why C over B (`30000 ms`) and A (`300000 ms`):** cuts automatic task restart latency after a 60 s partition by **~17×** vs A (`17.7–18.0 s` vs `307.6–308.0 s`) and **~2.1×** vs B (`37.8–38.1 s`), with first delivery at `19.9 s` vs `39.8–39.9 s` (note `caught_up_after_restore_s ≈ 80.6–81.3 s` is bounded by the remaining ~80 s of the 180 s workload). Zero rebalance loops on repeated 5 s cuts (`rep5-C-1`: 0 rebalances), clean Kafka and PostgreSQL outage recovery, and exact Bronze deduplication of Kafka at-least-once duplicates (`part60-A-1` 50 dups, `part15-A-1` 16 dups, `part15-C-1` 16 dups → 0 duplicate committed business facts).

---

## 4. CDC Health Classifier v2 (`scripts/ops/cdc_health.py`, Fresh)

* **Unit tests:** `15/15 PASS` in `0.001 s` (`tests/ops/test_cdc_health.py`).
* **10-minute idle-after-burst + real-stall live test (`idle10m-f1-C`, `delay=10000 ms`, `IDLE_TEST_RC=0`):**
  * **Burst (60 s, 4,800 rows):** v1 6/6 `HEALTHY_PROCESSING`, v2 6/6 `HEALTHY_PROCESSING`.
  * **Idle (601.4 s, 58 samples, 0 errors):** `max_unacked_changes=50`, `max_undelivered_changes=0`. **v1 produced 49 false `STALLED` alerts (0 `HEALTHY_IDLE`); v2 produced 58/58 `HEALTHY_IDLE` and 0 false `STALLED` alerts.**
  * **Real-stall negative control (150 s network disconnect + 500 rows):** `max_undelivered_changes=550`. v2 transitioned `HEALTHY_PROCESSING` (4) → `RECOVERING` (7) → **`STALLED` (2)** once the 90 s grace window elapsed.
  * **Automatic recovery:** network restored → recovered to **`HEALTHY_IDLE`** in **24.9 s** (`kafka_wait_s=0.8 s`); consistency `5300/5300` rows in Bronze, `0` missing, `0` unexpected, contiguous Delta versions `0..7`.

---

## 5. Spark UBI 10 (Python 3.12 + OpenJDK 21) Qualification & Full Regression (`f1`, Fresh)

* **Full 15-phase suite (`stokora-c05f1`, `runs/final-f1`):** **15/15 phases `rc=0`** (`bootstrap_pg_kafka` 56.6 s, `seed_and_cold_connect_spark` 28.4 s, `security` 9.1 s, `stream` 170.4 s, `cdc_latency` 23.3 s, `gold` 140.2 s, `retention` 17.1 s, `frozen` 34.9 s, `lifecycle` 61.7 s, 3 graceful stops 4.7–5.9 s, 3 warm starts 40.3–45.8 s).
* **Frozen STEP 07 parity (Python 3.12 + Red Hat OpenJDK 21):** **EXACT BIT-FOR-BIT PASS** — `run_id=ce12a62df218b8f6429efe47d094df8b9b15315beafa8f175658d9f96a0e6372`, 783 origins, 16,443 forecast rows, 800 scored/method; Naive `0.86125 / 21.2327%`, Seasonal Naive `0.03000 / 0.7396%`, Moving Average `0.73806 / 18.1955%`; all 4 SHA-256 checksums matched (`features` `9c25b92a…`, `forecasts` `3ed2d8ba…`, `labels` `31fa84e3…`, `coverage` `c8f57cbd…`); cold 13.88 s, warm 2.59 s, peak `1,285,955,584` B.
* **20,000-row backlog regression & PID/thread profile (`resilience/threads-u1`):** 20,000/20,000 rows in 20 batches, **60.4 s** (**331.1 rows/s**), 0 missing/unexpected, Delta versions `0..21`, idempotent re-run 0 batches in 10.7 s, Spark peak `1637.2 MiB`. Peak container PIDs **348 / 512**, peak JVM threads **339**, all three Spark SQL thread pools verified capped at **16**.
* **Integrity checks:** 74/74 protected historical hashes **PASS** (`protected-after-final.txt`); Gitleaks `v8.30.1` worktree (`852.62 KB`), branch history (`4 commits`), and evidence dir (`22.76 MB`) all **no leaks found** (`rc=0`); Compose config validation **PASS** (`rc=0`); canonical `stokora-local` untouched (4 exited containers on `stokora:local`, 0 leftover `stokora-c05*` containers or volumes).
* **Five business requirements (`A01`, `A02`, `P01`, `P02`, `D01`):** verified verbatim in `docs/requirements/BUSINESS_REQUIREMENTS.md` and traced in `BUSINESS_TRACEABILITY_MATRIX.md` with no unauthorized scope changes.
