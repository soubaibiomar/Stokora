# SEC-01 Cycle 04: PostgreSQL libxml2 remediation, Java inventory, performance closure and resilience

**Implementation agent:** Claude Opus (owner-designated). **Branch:** `claude/sec01-cycle04`, created from the local Cycle 03 commit `b28816985a42aab37582c9c347fee9a8e2fc690a` (`fix(security): enforce build and scanner integrity and qualify CA rotation`), which the owner authorized after reviewing the diff. **State:** uncommitted, unpublished, nothing promoted, canonical `stokora-local` untouched. **Dates:** 2026-12-07 to 2026-12-08. **Evidence:** engineering checkout `${USERPROFILE}/Documents/STOKORA/docs/evidence/sec-01-cycle04-claude/` (unpublished, outside Git).

Evidence labels:
* **fresh** — produced in this cycle on the exact images named below;
* **re-analysed** — earlier raw data, recomputed;
* **retained** — not repeated because the artifact did not change;
* **hypothesis** — not verified.

**Gates (see §12):**
* SEC-01: **PARTIAL**
* Supply-chain assurance: **FAIL** (0 CRITICAL, 71 HIGH on the candidate set; no waiver granted)
* Performance: **CONDITIONAL PASS** (PERF-01/02/03 closed; one resilience defect fixed on the candidate, see §7)
* Runtime adoption: **BLOCKED on owner**
* STEP 08: **BLOCKED**

## 1. Candidate set (fresh)

| Role | Tag | Exact image ID | Size | Change vs Cycle 03 c1 |
| --- | --- | --- | --- | --- |
| PostgreSQL | `stokora-postgres:sec01-cycle04-u2` | `sha256:3f82b8f2d51d4d48002480e8c3aa5e6ab017eed5a6c3c766185f27eac8b509b4` | 436 MB (c1: 726 MB) | New `postgres-ubi-runtime` target: UBI 10 minimal (`@sha256:d878ee3b…`) + PGDG `postgresql16-server-16.16-1PGDG.rhel10.3`, glibc 2.39, libxml2 2.12.5-15.el10_3.2, OpenSSL 3.5.9, distro CPython 3.12.16 |
| Kafka | `stokora-kafka:sec01-cycle03-c1` | `sha256:8b3601a67f77ffb3cbb03e46a22ad69449906d567316e809456c1446956173c7` | 548 MB | Unchanged (retained qualification, re-run in the full suite) |
| Connect | `stokora-connect:sec01-cycle03-c1` | `sha256:52fe12a1e9f17bc5f1094426895bc9b8f83b0687cd9d7c87a60cfbc2da63921d` | 599 MB | Unchanged |
| Spark | `stokora-spark:sec01-cycle04-s2` | `sha256:c8cc275c03fda9f5b9eb3f13a7e12302b8df2d337f997397062e0114db35d838` | 1,921 MB (c1: 1,952 MB) | `spark-connect_2.13-4.0.5.jar` removed (0 external references); CDC consumer caps Spark SQL thread pools (§7) |

Intermediate images: `postgres-u1` (`sha256:eadbbcab…`, failed the suite: no `openssl`, which `service.py` needs for credential provisioning; archived run `runs/u1-full-failed-missing-openssl/`) and `spark-s1` (`sha256:7dd4d87c…`, spark-connect removal only; full suite PASS, superseded by s2 after the resilience defect). Build log: `builds/sec01-cycle04-ids.txt`. Package manifests: [`sec01-cycle04-packages/`](sec01-cycle04-packages/).

The canonical project stays on `stokora:local` (`sha256:b135920112d9…`): 4 containers `exited`, 10 volumes, never started, recreated or restarted in this cycle.

## 2. Files changed (uncommitted on `claude/sec01-cycle04`)

| File | Change | Reason |
| --- | --- | --- |
| `infra/docker/Dockerfile` | New stages `ubi10-pgdg`, `postgres-ubi-python`, `postgres-ubi-runtime` (service UIDs 999/1000/1001/1003 preserved, `/usr/pgsql-16/bin` on `PATH`, same app files, `STOPSIGNAL SIGINT`). Spark bundle removes `spark-connect`. The Debian `postgres-runtime` stage is unchanged (rollback and baseline). | 4.1, 4.2 |
| `infra/docker/dnf-fail-closed.sh` | New fail-closed microdnf helper (exit 90/91/92/93) | Build integrity for the UBI stages |
| `infra/docker/pgdg16-el10.repo` | PGDG 16 repository: HTTPS, `gpgcheck=1`, `repo_gpgcheck=1`, `sslverify=1`, `skip_if_unavailable=0`; key pinned by SHA-256 in the Dockerfile and fingerprint-checked (`D4BF 08AE 67A0 B4C7 A1DB CCD2 40BC A2B4 08B4 0D20`) | 4.1 |
| `infra/docker/postgres-ubi-schema.lock` | Hash-pinned schema subset; `rpds_py` 0.30.0 cp312 wheel hash taken from PyPI; other hashes identical to `spark-gx.lock` | Python 3.12 on UBI |
| `pipelines/streaming/consume_cdc.py` | Static caps `spark.sql.{broadcastExchange,shuffleExchange,resultQueryStage}.maxThreadThreshold = 16` | Verified root cause, §7 |
| `scripts/security/verify_scan.py` | Detector check generalised to `[<type>] Detecting ` (RHEL wording) | UBI scans |
| `scripts/security/scan-expectations.json` | Roles `postgres-ubi`, `postgres-alpine-assessment`, `postgres-ubi-assessment` (minimal insert, CRLF kept) | Coverage expectations |
| `tests/integration/lambda/qualify_role_spark.py` | Asserts no `spark-connect_*.jar` and that `SparkConnectService` is not loadable | Guards the omission |
| `docs/requirements/BUSINESS_REQUIREMENTS.md`, `BUSINESS_TRACEABILITY_MATRIX.md` | New | Objectives 10/11 |
| `docs/security/SCANNER_INTEGRITY.md`, `docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md`, `docs/standards/PERFORMANCE_ACCEPTANCE_MATRIX.md`, `reports/audits/PRE_STEP_08_ISSUE_REGISTER.md`, `AGENTS.md` | Updated | Documentation |
| `reports/audits/SEC_01_CYCLE_04.md`, `SEC_01_CYCLE_04_FINDINGS.csv`, `sec01-cycle04-packages/`, `reports/performance/SEC_01_CYCLE_04_BASELINE.md` | New | Evidence |

## 3. PostgreSQL / libxml2 CVE-2026-6653 (fresh)

**Status upstream (re-checked):** Debian Trixie ships `2.12.7+dfsg+really2.9.14-2.1+deb13u3` (upstream 2.9.14); the Debian tracker marks Trixie `<no-dsa>` (minor issue), fixed only in forky/sid (2.15.4). Trivy reports it as "affected" and CRITICAL (NVD 9.8); Red Hat rates it Moderate 5.9, fixed in RHEL 9 by `libxml2-2.9.13-18.el9_9.1` (RHSA-2026:98468) and not affecting RHEL 10.

**Alternatives assessed** (`pg-alternatives/`; each probed for glibc/musl, collation order and version, `upper()`, XML, then scanned with integrity PASS):

| Option | libc / collation version | libxml2 | Scan C/H | Verdict |
| --- | --- | --- | --- | --- |
| Debian Trixie (c1, baseline) | glibc 2.41 / 2.41, linguistic | 2.9.14 (affected) | 1 / 58 | Current; CRITICAL stays until Debian ships a fix |
| Debian forky/sid | — | 2.15.4 | not built | Rejected: testing/unstable, not a supported release |
| Alpine `postgres:16.16-alpine` | **musl**, `en_US.utf8` version **NULL**, **bytewise** order (`A B Z1 _z a b … é`) | 2.13.9 | **1 / 39** (Go `stdlib` in gosu: CRITICAL; libxml2 7 HIGH) | Rejected: changes sort order of every existing text index and makes collation drift undetectable; adds a CRITICAL |
| UBI 9 + PGDG | glibc **2.34** (downgrade from 2.36), linguistic | 2.9.13-18.el9_9.1 (fixed) | 0 / 7 (expat, zstd, OpenSSL) | Rejected: residual HIGH and a glibc downgrade |
| **UBI 10 + PGDG** | glibc **2.39**, linguistic, identical order to Debian | 2.12.5-15.el10_3.2 | **0 / 0** (no finding of any severity) | **Selected candidate** |

No required library was removed and no unsupported binary added: the UBI image carries `postgresql16-server`, `postgresql16-contrib` (amcheck), `glibc-langpack-en`, OpenSSL and Python from Red Hat/PGDG signed repositories. Built-in extensions and the CDC role use only core `pgoutput`.

**Qualification of u2:** full suite PASS (`runs/u2-full`, then `runs/final-u2-s1` and `runs/final-u2-s2`); security phase (TLS 1.3, credential and plaintext rejection, Kafka SASL_SSL/ACL, Connect mTLS) PASS; offline scan 0/0 with 205 SBOM components; migration of a copy of the canonical Bookworm cluster (system ID 7709565779775143976) with amcheck 510/510 before and after, REINDEX + REFRESH ≤ 0.04 s per database, slot preserved; CA rotation + release start + CDC resume + rollback **45 PASS / 0 FAIL** (`ca-rotation/result.txt`; first run 43/2 archived: the harness used `tar`, absent from UBI minimal; fixed in the harness with Python `tarfile`, not by adding `tar` to the product image).

**libxml2 result:** **CVE-2026-6653 is absent from the candidate set.** It remains in the active canonical image and in the Debian targets until adoption or a Debian fix.

## 4. Spark / Java (fresh)

* Spark stays on **4.0.5** (the 4.1.2 probe was not repeated). No newer patch release exists on the qualified lines: Spark 4.0.5, Parquet 1.15.2 and Hadoop 3.4.3 are the latest of their lines; newer lines (Spark 4.3.0, Parquet 1.18.2, Hadoop 3.5.0, Delta 4.4.1) were assessed in Cycle 03 and are not re-probed without new evidence.
* **Verified safe omission:** `spark-connect_2.13-4.0.5.jar` has 0 references from any other JAR (`java/refscan.txt`); STOKORA does not use Spark Connect. Removed; the role test now asserts its absence (negative control: the updated test fails on c1, `runs/final-u2-s1/role-spark-negative-c1.txt`). This removes **1 occurrence**; its CVE ID remains via other JARs.
* **Not omittable:** `parquet-jackson` is referenced by core `parquet-hadoop` metadata classes (`ParquetMetadata`, `FileMetaData`, `ColumnChunkMetaData`, crypto key tools); `hadoop-client-runtime` carries the shaded Hadoop client used for all file I/O.
* Delta 4.0.1, the Kafka connector JARs, CPython 3.13.18, Great Expectations 1.19.0 and MLlib classes are unchanged; the role test (Derby/Hive-free catalog, Delta table, CPython worker, Hadoop, BC, Netty, Jackson 2.18.12, Guava 33.7.2, lz4 shuffle/broadcast, snappy Parquet) passes on s1 and s2.
* Remaining Java occurrences: `hadoop-client-runtime-3.4.3` 13, `parquet-jackson-1.15.2` 8, `spark-core_2.13-4.0.5` 2, `spark-network-common_2.13-4.0.5` 1 = **24**. **BLOCKED upstream.** Condition to resume: a Spark 4.0.x, Parquet 1.15.x or Hadoop 3.4.x patch release (or a Delta-compatible newer line) whose shaded dependencies clear these IDs.

## 5. Findings reconciliation (fresh, same 2026-12-07 database, no suppression)

**Cycle 03 "101 + 5 + 25 = 131 vs 130 HIGH":** the 131 rows are **1 CRITICAL + 130 HIGH occurrences**. By status: 101 `affected` (Debian, including the CRITICAL libxml2), 5 `fix_deferred` (Debian), 25 `fixed` upstream (bundled JARs). The counts were consistent; the earlier "130" counted HIGH only. **34 distinct IDs**; **45 distinct (ID, image) pairs**; **11 IDs appear in both PostgreSQL and Spark** (CVE-2025-69720, CVE-2026-119373, -119374, -119379, -16742, -54369, -76642, -78408, -78409, -78410, -9538), which is why per-image distinct counts add up to more than 34.

| Set | CRITICAL | HIGH | Distinct IDs | Cross-image IDs | By status (affected / deferred / fixed) | By type (OS / JAR) |
| --- | --- | --- | --- | --- | --- | --- |
| Cycle 03 c1 ×4 | 1 | 130 | 34 | 11 | 101 / 5 / 25 | 106 / 25 |
| **Cycle 04 (u2, c1, c1, s2)** | **0** | **71** | **27** | 0 | 46 / 1 / 24 | 47 / 24 |

Per image (Cycle 04): PostgreSQL 0/0, Kafka 0/0, Connect 0/0, Spark 0/71. **Removed IDs:** CVE-2026-6653 (libxml2), CVE-2026-74860, CVE-2026-86138, -86140, -86142, -86143, -86144 (PostgreSQL-only Debian IDs). **New IDs: none.** Per-occurrence inventory: [`SEC_01_CYCLE_04_FINDINGS.csv`](SEC_01_CYCLE_04_FINDINGS.csv); reconciliation script and both sets: `findings/`.

## 6. Scanner and build integrity (fresh)

* Verifier tests **22/22** as expected after the detector generalisation; every Cycle 04 scan returned integrity **PASS** (u1, u2, s1, s2 and the three assessment images).
* Negative tests **25/25** (`failclosed/results.txt`): the 15 Cycle 03 tests unchanged, plus UBI build without network and 9 microdnf cases; each failed for the intended reason (e.g. TLS: `Curl error (60) … unable to get local issuer certificate`).
* Embedded SBOMs: discovery ran on every image; the Spark `cryptography` wheel is unchanged, so the dated manual review of its embedded OpenSSL 4.0.3 still applies.
* **Integrity PASS ≠ vulnerability acceptance.** The candidate set still fails the supply-chain threshold on 71 HIGH.

## 7. Performance and resilience (details in the [Cycle 04 baseline](../performance/SEC_01_CYCLE_04_BASELINE.md))

| Item | Result | Label |
| --- | --- | --- |
| PERF-01 CDC latency | `poll.interval.ms = 500` retained (owner decision); the Cycle 01→02 change is recorded as *consistent with polling-phase variance*. No equivalence claim, no SLO. | retained data |
| PERF-02 Kafka cold start | 44.4 s (single in-suite health-detected reading) vs 43.9 s (Cycle 01 `first_healthy` median) are unlike statistics; the +2.0 s residual is the `service_ready` median difference (p = 0.115, 95 % −2.79…+3.80 s). Protocol readiness (`listener_open`) +0.70 s, health-detected +0.40 s, operator-visible +0.43 s (95 % upper bound +0.95 s). JDK 17 kept. No new trials: the upper bound is below one health-probe interval. **CLOSED (fixed).** | re-analysed |
| PERF-03 Connect memory | 3 + 3 controlled trials with `memory.stat`, NMT and JFR. Anon peak 352–416 MiB in both arms; W2−W1 idle anon +2.0…+4.3 MiB (no leak); heap after GC 34–41 MiB (`-Xmx256m`). The 617/571 MiB readings are **first-read page cache** charged to the cgroup (r3-1: file 167.7 MiB, 92 MiB mapped JARs → peak 554 MiB; suite runs: peak vs disk reads r = 0.971). No limit or JVM change. **Root cause identified, no defect.** | fresh |
| Bronze drain vs `pids_limit` | Every drain > 8 micro-batches failed at batch 9 (`pthread_create EAGAIN`, 482 JVM threads). Fixed by capping three Spark SQL pools at 16 (s2): 20,000-row backlog drains in one run (54.6 s, 366 rows/s, 346 threads peak). | fresh, **fixed** |
| Network partition (Connect) | No loss or duplicate, but Kafka catch-up 231.5/231.8 s after the workload versus 0.6 s in the control; cause: task fails on its stale replication connection and waits for the 5-min `scheduled.rebalance.max.delay.ms`; status shows `RUNNING` during the stall. | fresh, **OPEN** |
| Kafka down / PostgreSQL down 60 s | Caught up 0.6 / 0.7 s after the workload; 50 at-least-once duplicates in Kafka (Kafka-down) stored once in Bronze; 140 refused source batches (PostgreSQL-down) visible to the writer; no loss | fresh |

## 8. Functional regression (fresh, final set u2 / c1 / c1 / s2, project `stokora-c04s4`, `runs/final-u2-s2`)

All 15 phases rc = 0:
* **Security:** no published ports; PostgreSQL TLS 1.3 with credential and plaintext rejection; Kafka SASL_SSL and ACL denial; Connect mTLS; original identities, PKCS12 CA, least-privilege mounts.
* **CDC:** real non-empty Debezium snapshot (28 `r` receipts, two-tenant keys, quantities, LSNs); CRUD, delete/tombstone, quarantine; crash before commit (version zero, no acknowledgement) and after commit; fresh-offset replay preserves Delta log bytes; competing writer denied; retention watermark 33 vs checkpoint 28 fails closed.
* **Data quality:** 18 contract tests `OK`; GX; tenant isolation; late arrival; Gold `6 → 4 → 6`; synthetic as-of and category oracles; leakage checks (future target and prices perturbed, lags unchanged); chronological split.
* **Frozen STEP 07 parity:** features 783, forecasts 16,443, labels 783, coverage 16,443 — **all 4 SHA-256 identical** to the expected and archived values; naive 0.86125 / 21.2327 %, seasonal naive 0.03000 / 0.7396 %, moving average 0.73806 / 18.1955 %; 800 scored per method.
* **Lifecycle:** repeated stop/start preserved service IDs, slot, KRaft identity and Delta logs; graceful stops 5.5–6.1 s; warm starts 39.1–39.2 s.
* **Spark role test** PASS on s2 (and s1); negative control fails on c1 as designed.
* The same suite passed on u2 + Spark c1 (`runs/u2-full`) and u2 + Spark s1 (`runs/final-u2-s1`).
* **Protected hashes:** 74 OK / 0 not OK (`protected-after-cycle04.txt`; read-only mounts, `--network none`).

## 9. Business requirements (fresh documentation, no data change)

[`BUSINESS_REQUIREMENTS.md`](../../docs/requirements/BUSINESS_REQUIREMENTS.md) records A01, A02, P01, P02 and D01 verbatim in French with indicators, dimensions and global rules; KPI formulas and D01 methods are marked as proposals. [`BUSINESS_TRACEABILITY_MATRIX.md`](../../docs/requirements/BUSINESS_TRACEABILITY_MATRIX.md) maps each to source data, Gold tables and fields, missing data, existing/planned implementation, steps, algorithms, API, UI, functional and performance tests. Status: A01 PARTIAL (rotation and immobilised value BLOCKED: no acquisition cost), A02 PARTIAL (holiday/event/category BLOCKED), P01 PARTIAL (baselines qualified, MLlib BLOCKED by STEP 08), P02 PLANNED, D01 PLANNED (cost, supplier and budget inputs absent). Frozen datasets and historical acceptance unchanged; selling price is never used as acquisition cost; no supplier or inventory observation was invented.

## 10. Docker state and cleanup (fresh, `cleanup.txt`)

* **Canonical:** `stokora-local` 4 containers `exited` on `stokora:local` (`b135920112d9`), 10 volumes; never started in this cycle.
* All disposable projects (`stokora-c04s2/s3/s4`, `c04rot/c04rotbk/c04rb`, `c04m*`, `c04r*`) torn down: 0 containers, 0 volumes, 0 scan caches left.
* Removed only Cycle 04 probe images: `stokora-c04-assess:ubi9/ubi10`, `ubi9/ubi-minimal`, `postgres:16.16-alpine`, `postgres:16.16-alpine3.23`, `stokora-postgres:sec01-cycle04-u1`. No global prune. Rollback (`stokora:local`), Cycle 02/03 benchmark images and the candidates are kept.
* The owner's `tp_cdc` containers show `Exited (255)` about three hours before the end of this cycle. This agent never issued a stop or other command to them; the cause is not known.
* **Gitleaks** (`zricethezav/gitleaks@sha256:691af3c7…`, offline, redacted): worktree **no leaks**; evidence 4 `generic-api-key` hits, all the public CPython release-signing fingerprint in Trivy metadata, triaged as false positives with no allowlist change (`gitleaks-cycle04-triage.txt`). No `PRIVATE KEY` in the evidence.

## 11. Not done (by rule or by scope)

* No commit or push (Cycle 04 commit needs owner authorization); no image promotion; canonical credentials not rotated; canonical stack not adopted.
* No STEP 08 work, no MLlib training, no new data, no CVE exception, no scanner suppression.
* Connect partition recovery (5-min rebalance delay) diagnosed, not changed.
* No controlled page-cache drop (it would affect the whole shared Docker VM).

## 12. Gates

| Gate | Verdict | Reason |
| --- | --- | --- |
| Scanner/build integrity | **PASS** | 22/22 verifier, 25/25 negative tests, every scan integrity PASS |
| libxml2 CVE-2026-6653 | **Resolved on the candidate set**; OPEN on canonical until adoption | UBI 10 + PGDG, glibc-compatible, migration rehearsed |
| Supply-chain threshold | **FAIL** | 0 CRITICAL, **71 HIGH** in Spark (47 Debian Trixie without fix, 24 shaded JAR occurrences) |
| SEC-01 | **PARTIAL** | Remaining HIGH are upstream-blocked; no waiver authorized |
| Performance | **CONDITIONAL PASS** | PERF-01/02/03 closed; drain defect fixed and verified; partition recovery delay open (no data loss) |
| Runtime adoption | **BLOCKED on owner** | Candidates qualified, not promoted |
| STEP 08 | **BLOCKED / not eligible** | SEC-01 not PASS and no owner authorization |

**Remaining blockers and resume conditions:**
1. Spark Debian Trixie HIGH (46 affected + 1 deferred): resume when Debian publishes fixes, or when the owner approves evaluating a non-Debian Spark base (the UBI path proven here for PostgreSQL is a candidate approach, not yet assessed for Spark/CPython 3.13/GX).
2. Shaded JAR HIGH (24): resume when a Spark 4.0.x/Parquet 1.15.x/Hadoop 3.4.x patch, or a Delta-compatible newer line, clears them.
3. Owner decisions: adopt u2/s2 on canonical (migration + CA rotation runbooks), rotate canonical credentials, decide a CDC latency/RTO budget and the Connect rebalance delay.

## 13. Questions and answers

1. **Why UBI and not Alpine, if Alpine's libxml2 is not affected?** Alpine uses musl: `en_US.utf8` sorts bytewise with no collation version, so every existing text index would order differently and future drift would be invisible; the official image also adds a Go CRITICAL (gosu). UBI 10 keeps glibc semantics (identical probe order) with a versioned collation.
2. **Is a UBI 10 RPM build "unsupported" PostgreSQL?** No. PostgreSQL comes from the PGDG RHEL 10 repository (the PostgreSQL project's own packages), signed with a pinned key; the base and system libraries come from Red Hat's freely redistributable UBI repositories.
3. **Did removing spark-connect lower the distinct CVE count?** No. It removed one occurrence; that ID is still present in other Spark JARs. It reduces attack surface and the inventory without claiming a CVE closure.
4. **Why change Spark thread settings when the brief said not to change JVM settings without evidence?** The evidence is a reproduced failure (`EAGAIN` at 482 threads, pool-by-pool growth) and a verified fix (20,000 rows in one drain at 346 threads). The JVM flags and the 512 PID hardening limit are unchanged; only three Spark SQL pool ceilings in the CDC consumer are set.
5. **Was the 617 MiB Connect peak a leak?** No. It is page cache charged on first read of image files; anon memory and heap after GC are stable across two identical workloads.
6. **Is the network-partition behaviour a data-integrity problem?** No: zero loss and zero duplicates in both runs. It is an availability/latency issue (≈ 5 min stall hidden behind a `RUNNING` status), recorded as open.
7. **Does integrity PASS mean the images are acceptable?** No. Integrity only proves the scan is complete and about the right image; acceptance still fails on 71 HIGH.

