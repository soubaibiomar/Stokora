# Pre-STEP-08 issue register

The baseline is the published unified Compose milestone b9d41ed. Statuses apply to the named scope. The associated [handover readiness review](STOKORA_HANDOVER_READINESS.md) distinguishes new tests and retained results.

| Priority | Issue and evidence | Fix and acceptance method | State |
|---|---|---|---|
| P0 | Shared image scanned with 11 critical and 225 high occurrences. | Qualify signed replacements against exact runtime digests, SBOM, TLS and ACL checks, data continuity, resource limits and unchanged STEP 07 parity. Keep all unknown rows in the gate. | FAIL, SEC-01 PARTIAL |
| P0 | Official Bookworm libxml2 and SQLite findings, PostgreSQL collation constraints. | Use provider-supplied fixes or separately qualify a supported migration. Assert exact collation, slot and row identity. Keep the active image while blocked. | BLOCKED for promotion |
| P0 | Python 3.10.22 is end-of-life. The live parser reports Expat 2.8.5. The older Jammy Python/Expat finding is a different artifact. | Qualify a supported official interpreter, compatible Expat, new hashes for native wheels, GX and Spark/Delta regressions. The 3.12 candidate passed scoped runtime checks and failed supply-chain clearance. | OPEN for adoption |
| P0 | Real M5 source terms and authorized acquisition remain unresolved. | Obtain dated, scope-specific terms from the organizer or authorized rights holder and record provenance before handling data. | BLOCKED |
| P0 | Historical Gold has incomplete arrival and revision visibility. | Keep synthetic validation strict. Obtain genuine source arrival and version metadata before claiming real historical parity. | BLOCKED externally |
| P0 | Delta active write and log-commit disk exhaustion. | Use a capped tmpfs, force actual Parquet and metadata failures, verify table history, retry idempotently after capacity restoration. | PASS for bounded synthetic test |
| P1 | Retired archive and local backup restore. | Verify DPAPI archive digest and restore an encrypted backup of the stopped volume into isolated synthetic storage. Check readiness, Kafka and CDC/Gold replay. | See readiness review |
| P1 | Off-host recovery lacks an independent destination. | Obtain a separate host, backup destination, secure key custody and approval. Reconcile results after full restore. | NOT RUN |
| P1 | Host encryption query denied by Windows. | Confirm protection of the storage that backs Docker and backup targets using owner-provided elevated attestation. | BLOCKED |
| P1 | Legacy Kafka outage workflow is historical. | Keep the canonical post-commit test. Rehearse a distinct isolated outage when the requested scope includes it. | Retained evidence, fresh outage NOT RUN |
| P2 | Availability schema accepted coercible dates, malformed or negative revision keys. | Reject ambiguous types and negative revisions before point-in-time joining. Test UTC boundaries, tenant, late corrections and invalid inputs. | PASS on synthetic fixture |
| P2 | Fresh developer setup and prior private evidence boundary. | Build and run a fresh checkout with no borrowed volumes. Document private frozen artifacts and prerequisites. | See readiness review |
| P3 | Agent and developer onboarding lacked a root handover. | Add agent rules, entry-point commands, operational guide and checklist. Check links and commands. | Covered by this milestone |

## SEC-01 Cycle 01 supported dependency updates (2026-12-03)

An isolated candidate image (`stokora:sec01-cycle01`, `sha256:3c8649186b6a349ca45e31125e1f3ede14ddf6fc71e9a8f5fb290cd68f106e03`) qualified coherent Hadoop `3.4.1 → 3.4.3` (relocated Avro `1.11.4`), Bouncy Castle `bcprov-jdk18on` `1.80 → 1.87`, Netty `4.1.118.Final → 4.1.141.Final` (21 aligned JARs), and omission of unused `/opt/spark/examples` and `/opt/spark/jars/connect-repl` (retaining Gosu removal). Fresh Trivy 0.77.0 same-DB scans reduced findings from `10 CRITICAL / 195 HIGH` (`165590623166`) to **`4 CRITICAL / 156 HIGH`** (0 newly introduced CVEs). All 18 contracts, isolated 4-service TLS/SASL_SSL/mTLS/ACL, 28-row non-empty snapshot, pre/post-commit crash recovery, replay, expired-offset denial, Gold `6 → 4 → 6`, frozen STEP 07 parity (all 4 SHA-256 hashes), and 74/74 protected hashes passed. **SEC-01 remains PARTIAL, supply-chain assurance FAIL, and STEP 08 BLOCKED** due to upstream blockers (Derby `10.16.1.1` / Java 17, Bookworm `libxml2` and `libsqlite3-0`), Python 3.10 EOL, and remaining HIGH occurrences. Active `stokora-local` remains on `stokora:local` (`b135920112d9`). [Cycle 01 audit](SEC_01_CYCLE_01.md)

## SEC-01 Cycle 02 role-specific qualification (2026-12-07)

The release set comprises PostgreSQL 16.16 Trixie r6, Kafka r3, Connect r3 and Spark r6 (CPython 3.13.18, in-memory catalog). Under the 2026-12-07 Trivy 0.77.0 database it scans at **1 CRITICAL / 130 HIGH across 34 distinct IDs**. The Cycle 01 image scans at 4 / 147 / 66 under the same database. Derby, SQLite CVE-2025-7458 and the MiniZip row are gone from every release image. The full functional, security, crash, replay, retention and frozen-parity suite passes on the exact images, and the upgrade from copied state is rehearsed. [Cycle 02 audit](SEC_01_CYCLE_02.md) · [per-finding inventory](SEC_01_CYCLE_02_FINDINGS.csv) · [performance baseline](../performance/SEC_01_CYCLE_02_BASELINE.md)

| Priority | Issue and evidence | Fix and acceptance method | State |
|---|---|---|---|
| P0 | Debian libxml2 CVE-2026-6653 in PostgreSQL (`2.12.7+dfsg+really2.9.14-2.1+deb13u3`, linked by `postgres`), no Debian fix | Rebuild once Debian ships a fix (the build now fails on index fetch errors); rescan; rerun the suite | OPEN, upstream |
| P0 | 106 HIGH occurrences in Debian Trixie base packages without vendor fixes (util-linux, ncurses, systemd libraries, libacl, perl-base, SQLite, libxml2) | Track the Debian tracker; rebuild and rescan when fixes are published | OPEN, upstream |
| P1 | 25 HIGH occurrences shaded inside Hadoop 3.4.3, Parquet 1.15.2 and Spark 4.0.5 JARs | Dedicated cycle: Spark 4.1+ with matching Delta, Hadoop 3.5 and Parquet 1.16+, with full frozen-parity requalification | PLANNED |
| P1 | The canonical legacy CA lacks Key Usage; Python 3.13 rejects it | Rehearse CA rotation on copied canonical state, preserving IDs, slot and offsets; owner approval before adoption | NOT RUN |
| P1 | Adoption of the release set on canonical `stokora-local` | [Collation runbook](../../docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md) plus CA rotation, with a verified backup; owner decision | BLOCKED on owner |
| P1 | PERF-01: CDC median latency up ~130–245 ms in the Debezium → Kafka producer segment | Isolate Connect JDK 17 vs 21, then producer and poll settings; fix or owner-accepted justification | OPEN |
| P2 | PERF-02: Kafka cold start +6 s (single-sample baseline) | Repeat the baseline ×3; profile JVM start under the 1 CPU limit | OPEN |
| P2 | Spark stage lacks `--error-on=any`; analyser-type scan check is manual | Apply at the next Spark rebuild; automate the scan check | PLANNED |

SEC-01 remains **PARTIAL**, supply-chain assurance **FAIL** and STEP 08 **BLOCKED**.

## SEC-01 Cycle 03 performance remediation and adoption preparation (2026-12-07)

Candidate set `sec01-cycle03-c1`, uncommitted on `claude/sec01-cycle03`:
* PostgreSQL `493af144…`
* Kafka `8b3601a6…` (Temurin 17 JRE)
* Connect `52fe12a1…`
* Spark `ffb9ab66…`

Results under the same 2026-12-07 database:
* The scan is unchanged at **1 CRITICAL / 130 HIGH / 34 distinct**, identical to the Cycle 02 CVE set.
* The full suite and frozen parity pass, with all 4 SHA-256 values identical. Protected hashes 74/0.
* Canonical `stokora-local` is untouched.

[Cycle 03 audit](SEC_01_CYCLE_03.md) · [findings](SEC_01_CYCLE_03_FINDINGS.csv) · [performance baseline](../performance/SEC_01_CYCLE_03_BASELINE.md)

| Priority | Issue | Cycle 03 result | State |
| --- | --- | --- | --- |
| P0 | libxml2 CVE-2026-6653 in PostgreSQL | Still no Debian fix; fail-closed build guarantees pickup on rebuild | OPEN, upstream |
| P0 | Debian Trixie HIGH without vendor fixes (+4 util-linux IDs vs Cycle 01, `<no-dsa>`) | Unchanged | OPEN, upstream |
| P1 | 25 shaded HIGH occurrences (Hadoop 3.4.3, Parquet 1.15.2, Spark 4.0.5) | Spark 4.1.2/4.2.1/4.3.0 and Hadoop 3.5.0 assessed: functional probe 8/8, but no release clears them (4.1.2 adds a CRITICAL) | BLOCKED upstream; recheck triggers recorded |
| P1 | Legacy CA lacks Key Usage | `rotate_tls.py`, rehearsed on copies with collation migration and rollback, 45/45 | PASS on copies; canonical BLOCKED on owner |
| P1 | Canonical adoption of the role-specific set | Runbooks updated and rehearsed | BLOCKED on owner |
| P1 | PERF-01 CDC latency | No JDK effect (p = 0.296); Debezium 500 ms poll cycle, confirmed causally | CLOSED (explained); latency budget is an owner decision |
| P2 | PERF-02 Kafka cold start | JDK 21 CLI start-up cost confirmed; Kafka moved to JDK 17: 44.4 s vs 43.9 s (Cycle 01) | FIXED; +2.0 s residual OPEN (p = 0.115) |
| P2 | PERF-03 Connect `memory.peak` 617 MiB vs 437–449 MiB (n = 1) | New | OPEN: repeat with `memory.stat` |
| P2 | Spark stage lacks `--error-on=any`; manual analyser check | Fail-closed apt/apk helpers in all package stages (15/15 negative tests); verifier automated, including embedded SBOMs (22/22) | CLOSED |
| P2 | Embedded `pkg:generic/openssl@4.0.3` in the `cryptography` wheel | Manual review: Moderate only, fixed in 4.0.4 | Tracked; re-review on wheel change |
| P2 | Network partition, sustained backpressure, retry storms | Not exercised | NOT TESTED |

SEC-01 remains **PARTIAL**, supply-chain assurance **FAIL** and STEP 08 **BLOCKED**.

## SEC-01 Cycle 04 PostgreSQL remediation, resilience and business traceability (2026-12-08)

Candidate set, uncommitted on `claude/sec01-cycle04` (base `b288169`):
* PostgreSQL `3f82b8f2…` (UBI 10 minimal + PGDG 16.16, glibc 2.39)
* Kafka `8b3601a6…` and Connect `52fe12a1…` (Cycle 03 c1, unchanged)
* Spark `c8cc275c…` (s2: `spark-connect` removed, CDC consumer thread caps)

Same 2026-12-07 database: **0 CRITICAL / 71 HIGH / 27 distinct** (Cycle 03: 1 / 130 / 34); 7 IDs removed, 0 new. Full suite and frozen parity PASS (4 hashes identical); protected hashes 74/0; canonical untouched.

[Cycle 04 audit](SEC_01_CYCLE_04.md) · [findings](SEC_01_CYCLE_04_FINDINGS.csv) · [performance baseline](../performance/SEC_01_CYCLE_04_BASELINE.md) · [business traceability](../../docs/requirements/BUSINESS_TRACEABILITY_MATRIX.md)

| Priority | Issue | Cycle 04 result | State |
| --- | --- | --- | --- |
| P0 | libxml2 CVE-2026-6653 in PostgreSQL | UBI 10 + PGDG candidate u2: 0/0 findings; Alpine (musl collation, gosu CRITICAL) and UBI 9 (7 HIGH, glibc downgrade) rejected; migration + CA rotation + rollback rehearsed 45/0 | RESOLVED on candidate; OPEN on canonical until owner adoption |
| P0 | Debian Trixie HIGH without fixes | Now only in Spark: 46 affected + 1 deferred | OPEN, upstream (or owner-approved non-Debian Spark base) |
| P1 | Shaded JAR HIGH (Hadoop 3.4.3, Parquet 1.15.2, Spark 4.0.5) | 25 → 24 occurrences (`spark-connect` omitted, 0 references); `parquet-jackson` not omittable | BLOCKED upstream; resume on a patch release |
| P1 | Findings reconciliation 101 + 5 + 25 vs 130 | 131 = 1 CRITICAL + 130 HIGH; 34 distinct; 11 cross-image IDs; 45 (ID, image) pairs | CLOSED |
| P1 | Canonical adoption, credential rotation | Runbooks extended for UBI | BLOCKED on owner |
| P1 | Bronze drain fails after 8 micro-batches (Spark threads vs `pids_limit` 512) | Root cause: Spark SQL cached pools; capped at 16; 20,000-row backlog drains in one run | FIXED on candidate s2 |
| P2 | Connect stalls ≈ 5 min after a network partition (`scheduled.rebalance.max.delay.ms` default) while status shows RUNNING | No loss/duplicates; reproduced twice | OPEN (owner/next cycle) |
| P2 | PERF-01 | 500 ms poll retained; no equivalence claim | CLOSED (policy) |
| P2 | PERF-02 | Statistics reconciled; operator-visible upper bound +0.95 s | CLOSED (fixed) |
| P2 | PERF-03 | Page cache on first read; anon stable; no leak | CLOSED (root cause, no defect) |
| P2 | Network partition, backpressure, retry storms, backlog | Exercised (control, partition ×2, Kafka down, PostgreSQL down, 20k backlog) | TESTED; see rows above |
| P2 | Business requirements A01–D01 | Recorded verbatim; traceability matrix; cost/supplier/holiday data absent | DOCUMENTED; implementation PARTIAL/PLANNED |

SEC-01 remains **PARTIAL**, supply-chain assurance **FAIL** (71 HIGH) and STEP 08 **BLOCKED**.

## SEC-01 Cycle 05 Spark UBI 10, Connect rebalance tuning, CDC health v2 and scanner coverage (2026-12-08)

Candidate set `f1`, uncommitted on `claude/sec01-cycle05` (base `61b97d1`; initiated by Claude Opus, completed by Gemini 4):
* PostgreSQL `25ab9d9a…` (UBI 10 + PGDG 16.16)
* Kafka `7c92d732…` (Alpine + Temurin 17 JRE)
* Connect `47528011…` (Alpine + JDK 21 + `scheduled.rebalance.max.delay.ms=10000`)
* Spark `55f18102…` (UBI 10 + CPython 3.12.16 + Red Hat OpenJDK 21.0.13.1)

Same 2026-12-07 database: **0 CRITICAL / 24 HIGH / 16 distinct** (Cycle 04: 0 / 71 / 27; **0 OS HIGH** across all 4 images; 4/4 `verify_scan.py` PASS). Full 15-phase suite, 20,000-row backlog drain (60.4 s, 331.1 rows/s, peak 348/512 PIDs), 14-scenario rebalance matrix, 10-minute idle-after-burst + real-stall CDC health v2 verification, frozen STEP 07 4-hash parity, and 74/74 protected hashes all PASS. Canonical `stokora-local` untouched.

[Cycle 05 audit](SEC_01_CYCLE_05.md) · [performance baseline](../performance/SEC_01_CYCLE_05_BASELINE.md)

| Priority | Issue | Cycle 05 result | State |
| --- | --- | --- | --- |
| P0 | Debian Trixie HIGH in Spark (47 occurrences) | Eliminated via Spark UBI 10 (`spark-ubi-runtime`, CPython 3.12.16, Red Hat OpenJDK 21; 122/122 RPMs matched, 0 OS HIGH) | **RESOLVED on candidate `f1`** |
| P0 | Trivy RHEL detector skipped 4 PGDG RPMs in UBI PostgreSQL | `verify_scan.py` enforces RPM vendor inventory (29/29 tests); dated manual review of PGDG 16.16 confirms 0 open advisories | **CLOSED (coverage enforced)** |
| P1 | 24 shaded JAR HIGH occurrences (16 distinct CVEs in Hadoop 3.4.3, Parquet 1.15.2, Spark 4.0.5) | Verified 1:1 with `upstream-blocker-register.csv`; no supported upstream patch clears them | **BLOCKED upstream** |
| P2 | Connect stalls ≈ 5 min after network partition (`scheduled.rebalance.max.delay.ms=300000`) | 14-scenario matrix qualified `scheduled.rebalance.max.delay.ms=10000` (60 s partition task restart `17.7/18.0 s`, 0 missing/unexpected, 0 rebalance loops on repeated 5 s cuts); applied via `worker.properties` + `service.py` | **FIXED on candidate `f1`** |
| P2 | CDC health probe v1 false `STALLED` after burst idle | `scripts/ops/cdc_health.py` v2: 15/15 unit tests PASS; 601.4 s idle-after-burst 58/58 `HEALTHY_IDLE` (0 false STALLED vs 49 in v1); 150 s real-stall negative control detected `STALLED` and recovered in 24.9 s | **FIXED & VERIFIED** |
| P1 | Canonical adoption & credential rotation | Candidates qualified, not promoted | **BLOCKED on owner** |

SEC-01 remains **PARTIAL**, supply-chain assurance **FAIL** (24 upstream-blocked JVM HIGH), Performance **PASS**, Reliability & Resilience **PASS**, and STEP 08 **BLOCKED**.

## SCALE-01 distributed Gold, quality validation and storage efficiency (2026-12-08)

Candidate Spark image `stokora-spark:scale01-s1` (`sha256:dfb0c3ba6336cd000dd36ed0840568d6ca815591ba1764587a113aca120a4263`), uncommitted on `gemini/scale01` (branched from Cycle 05 local commit `e5cf54c` on `claude/sec01-cycle05`), paired with Cycle 05 `f1` PostgreSQL, Kafka, and Connect.

| Priority | Issue | SCALE-01 result | State |
| --- | --- | --- | --- |
| P1 | Gold driver-side `take(10001)` failing above 10,000 Bronze rows (F1) | Replaced by distributed Spark SQL Silver/Gold (`pipelines/silver/distributed.py`, `pipelines/gold/publish.py`) + explicit bound `STOKORA_GOLD_MAX_SOURCE_ROWS=1_000_000`; verified to **500,000 CDC Bronze rows** (`35.39 s`, `7,064.1 events/s`, `2,146.7 MiB` peak) | **RESOLVED on `gemini/scale01`** |
| P1 | Driver-side pandas Great Expectations bottleneck | Replaced by Spark-native 11-expectation `validate_spark(df)` (`pipelines/quality/silver.py`) matching pandas GX on all 11 negative controls | **RESOLVED on `gemini/scale01`** |
| P1 | Multi-rebuild distributed Gold hitting `pids_limit=512` (`bronze.spark_session()` lacked thread caps) | Applied the 3 Spark SQL thread-pool caps of 16 to `pipelines/storage/bronze.py`; 15/15 isolated suite phases `rc=0` | **FIXED & VERIFIED** |
| P2 | Incremental Silver/Gold mart updates (SCALE-01C) | Evaluated; full-rebuild distributed oracle retained to guarantee exact equivalence across late arrivals, date moves, calendar/price corrections, and overlap approvals | **DEFERRED to SCALE-02** |
| P2 | Delta storage growth & small-file efficiency (SCALE-01D / J3) | Measured across 5 consecutive snapshots (`2` Parquet + `4` log files/snapshot at `<50k` rows; adaptive `2..8` files; `5` files at `225k` rows); zero destructive `VACUUM` on protected volumes | **MEASURED & BOUNDED** |

Offline Trivy 0.77.0 scan `PASS` integrity at **0 CRITICAL / 24 HIGH / 16 distinct** (`0` new CVEs, `552` SBOM components); frozen STEP 07 4-hash parity exact; 20,000-row backlog `60.8 s` / `328.9 rows/s` (`0` missing/`0` unexpected); `74/74` protected hashes intact; Gitleaks `0` leaks; canonical `stokora-local` untouched. [SCALE-01 acceptance](SCALE_01_ACCEPTANCE.md) · [SCALE-01 baseline](../performance/SCALE_01_BASELINE.md)

SEC-01 remains **PARTIAL**, supply-chain assurance **FAIL** (24 upstream-blocked JVM HIGH), and STEP 08 **BLOCKED**.

## SCALE-02 incremental Silver/Gold, atomic recovery and Delta compaction (2026-12-08)

Candidate Spark image `stokora-spark:scale02-s1` (`sha256:90ef152d32a7e7457dd8bdb4b24e868f1b48d40690280e25e61cf1563382a438`), uncommitted on `gemini/scale02` (branched from SCALE-01 local commit `eb59ff7` on `gemini/scale01`), paired with Cycle 05 `f1` PostgreSQL, Kafka, and Connect.

| Priority | Issue | SCALE-02 result | State |
| --- | --- | --- | --- |
| P1 | Full snapshot recomputation on every CDC publish (SCALE-02A/B) | Implemented incremental change detection (`pipelines/gold/incremental.py`) + affected-key/affected-series recomputation with explicit full-rebuild fallback and bit-for-bit oracle parity across all 12 marts (`2.15×` faster at 500k rows / `0.1%` delta, `2.07×` at `1%`, `1.73×` at `10%`, `0.503 s` no-change) | **RESOLVED on `gemini/scale02`** |
| P1 | Atomic publication barrier & crash recovery (SCALE-02C) | Single atomic Delta commit per snapshot + `gold_view` `quality` manifest barrier; pre/post-commit crash and replay verified | **VERIFIED on `gemini/scale02`** |
| P2 | Delta small-file accumulation (SCALE-02D / J3) | Implemented non-destructive `compact_table()` (`OPTIMIZE` + `writer_lock` + logical checksum parity, zero `VACUUM`, `20 → 1` active files on `1.96M` rows in `10.31 s`) + [maintenance runbook](../../docs/runbooks/DELTA_STORAGE_MAINTENANCE.md) | **RESOLVED on `gemini/scale02`** |

Offline Trivy 0.77.0 scan `PASS` integrity at **0 CRITICAL / 24 HIGH / 16 distinct** (`0` new CVEs, `552` SBOM components); 15/15 isolated suite phases `rc=0`; frozen STEP 07 4-hash parity exact; 20,000-row backlog `67.4 s` / `296.7 rows/s` (`0` missing/`0` unexpected); `74/74` protected hashes intact; Gitleaks `0` leaks; canonical `stokora-local` untouched. [SCALE-02 acceptance](SCALE_02_ACCEPTANCE.md) · [SCALE-02 baseline](../performance/SCALE_02_BASELINE.md)

## Pre-STEP 08 final qualification (2026-12-08)

Committed locally on `gemini/pre-step08-final` (`93d95c7`): targeted 20k CDC thread/PID profiling passed (`346/512` PIDs, `337` JVM threads, `16/16/16` SQL caps), upstream advisory check confirmed no supported Spark 4.0.x/Hadoop 3.4.x/Parquet 1.15.x patch clears the 16 remaining HIGH CVEs, and [business KPI data contracts](../../contracts/business_kpis.md) + [synthetic dataset specification](../../docs/data/SYNTHETIC_DATASET_SPEC.md) + contract tests (`3/3 PASS`) were established. [Pre-STEP 08 Final Readiness](PRE_STEP_08_FINAL_READINESS.md)

## DATA-01 synthetic business dataset implementation & qualification (2026-12-08)

Committed locally on `gemini/data01` (`e48d5d6`), candidate Spark image `stokora-spark:data01-s1` (`sha256:a8ca8ae1…`): implemented deterministic `sim-spec-v1.0` generator (`pipelines/generators/business_dataset.py`, 4 profiles up to 1,096 days / 3 annual cycles), batch Delta Bronze ingestion with idempotency & quarantine (`pipelines/batch/import_business_sim.py`), [data dictionary](../../docs/data/DATA_01_DICTIONARY.md), and automated quality/conservation/leakage/A01–D01 readiness tests (`PASS`). [DATA-01 acceptance](DATA_01_ACCEPTANCE.md)

## BUSINESS-01 Silver/Gold business integration & analytical KPIs (2026-12-08)

Committed locally on `gemini/business01` (`fc12ede`), candidate Spark image `stokora-spark:business01-s1` (`sha256:c200506f…`): implemented Silver business integration (`pipelines/silver/business.py`), 6 authorized A01/A02 Gold KPI marts (`pipelines/gold/business_marts.py`, [KPI dictionary](../../docs/data/BUSINESS_KPI_DICTIONARY.md)), attempt-scoped atomic manifest barrier, incremental fact-append recomputation + dimension-change `full_rebuild` fallback, and independent KPI oracle & authorization isolation tests (`PASS`).

## API-01 secure business analytics API for A01 & A02 (2026-12-08)

Committed locally on `gemini/api01` (`fcd3d21`), candidate API image `stokora-api:api01-s1` (`sha256:7be3ac8e3fb95f6e236409742e5e1ae33ef677620e551177bc57a5cfc28575be`): hardened publication-attempt identity with unique `publish_attempt_id` (`uuid4().hex`) in `pipelines/gold/business_marts.py` and implemented the secure FastAPI serving layer (`services/api/`: 11 endpoints, HS256 JWT + RBAC/ABAC + `_delta_log`-versioned manifest cache + scope-aware LRU cache, `27/27` live HTTP E2E PASS). [API-01 acceptance](API_01_ACCEPTANCE.md) · [API-01 baseline](../performance/API_01_BASELINE.md)

## UI-01 secure Next.js Business Intelligence application with GSAP (2026-12-08)

Committed locally on `gemini/ui01` (`342dff4`), candidate Frontend image `stokora-web:ui01-s1` (`sha256:4a43e229…`, `0 CRITICAL / 0 HIGH / 0 MEDIUM / 0 LOW` on both image & lockfile): implemented Next.js `16.5.1` + TypeScript `5.9.3` + GSAP `3.15.1` BI application (`services/web/`) for A01 and A02. Functional UI acceptance **PASS** within tested scope; visual conformity **NOT VERIFIED** pending comparison against the 5 original external references. [UI-01 acceptance](UI_01_ACCEPTANCE.md) · [UI-01 baseline](../performance/UI_01_BASELINE.md)

## DECISION-01 standalone D01 replenishment optimization engine (2026-12-08)

Committed locally on `gemini/decision01` (`68b0a12`): implemented standalone HiGHS MILP optimization engine (`services/decision/`, `d01-milp-v1.0`, reusing already hash-locked `scipy==1.15.3`, `0` new dependencies/CVEs) with exact integer minor-unit monetary arithmetic, MLlib-independent `ForecastInputRecord` boundary, MOQ/multiple/lead-time/anti-overstock constraints, mandatory `pending_human_approval`, and `24/24` exhaustive brute-force oracles, negative controls, DATA-01 scenarios, and scale benchmarks (`N=30..200` `OPTIMAL` in `22–115 ms`; `N=500` `TIME_LIMIT` at `0.0078%` gap). Formal STEP 09 not claimed; D01 remains **PARTIAL**. [DECISION-01 acceptance](DECISION_01_ACCEPTANCE.md) · [DECISION-01 baseline](../performance/DECISION_01_BASELINE.md)

## STEP 08 predictive intelligence with Spark MLlib and MLflow (2026-12-08)

Committed locally on `gemini/step08` (`b1d0f5d`): `10/10` E2E PASS (`STEP 08A–08D`). [STEP 08 acceptance](STEP_08_ACCEPTANCE.md) · [MODEL_EVALUATION.md](../../docs/ml/MODEL_EVALUATION.md)

## STEP 09 integrated predictive and decision intelligence (2026-12-08)

Committed locally on `gemini/step09` (`eefc1c7`): `9/9` STEP 09A/09B + `15/15` STEP 09E live HTTP/PostgreSQL PASS. [STEP 09 acceptance](STEP_09_ACCEPTANCE.md)

## STEP 10 complete business application, predictive UI, decision workflows & GSAP (2026-12-08)

Branch `gemini/step10` (uncommitted, from `eefc1c7`), candidate frontend `stokora-web:step10-s1` (`sha256:8332ebbb…`, `0C/0H/0M/0L`, `39` SBOM components, `0` new npm deps): activated P01 (`/previsions`), P02 (`/previsions-saisonnieres`), D01 (`/reapprovisionnement`), and human approval/audit (`/decisions`) alongside A01/A02 with double-submit CSRF BFF (`23` routes), verified by real Chrome CDP (`LCP=244 ms`, `CLS=0.0213`, `0` console/page errors, `0 px` overflow across 6 viewports, `12` runtime PNG screenshots). Visual conformity against the 5 external references & owner visual approval remain `NOT VERIFIED`. **Governance invariants preserved:** `SEC-01: PARTIAL`, supply-chain assurance `FAIL`, canonical deployment `BLOCKED`, production release `BLOCKED`. [STEP 10 acceptance](STEP_10_ACCEPTANCE.md) · [STEP 10 baseline](../performance/STEP_10_BASELINE.md)

## Independent STEP 01–07 certification

The independent review retained the SEC-01 PARTIAL and STEP 08 BLOCKED gates. It distinguished the supported benchmark workflow from a separate PostgreSQL-to-forecast synthetic oracle. The Gold synthetic product allowlist and published forecast input scope remain explicit. [Certification and requirements evidence](STOKORA_STEPS_01_07_CERTIFICATION.md) · [STEP 08 prerequisites](../../docs/STEP_08_ENTRY_CONTRACT.md)

---

## STEP 11 Supply-Chain Vulnerability Findings (`2026-12-08`, Trivy `0.77.0` Offline, Zero Waivers)

> **Governance Note:** Owner authorization for isolated synthetic development on residual Spark JVM CVEs (`24` HIGH / `16` distinct) does **NOT** waive or authorize new upstream vulnerabilities in STEP 11 images. All findings below independently maintain `Supply-chain assurance: FAIL`, `Canonical deployment: BLOCKED`, and `Production release: BLOCKED`.

| Issue ID | Image | CRITICAL (Total / Distinct) | HIGH (Total / Distinct) | STOKORA Delta | Status |
|---|---|---|---|---|---|
| `STEP11-SEC-01` | `prom/prometheus:v3.2.1` | `4 / 2` | `108 / 52` | Upstream Go stdlib/deps | **OPEN — BLOCKS CANONICAL/PROD** |
| `STEP11-SEC-02` | `grafana/grafana:11.5.2` | `9 / 6` | `143 / 79` | Upstream Alpine 3.20 / Go / Node | **OPEN — BLOCKS CANONICAL/PROD** |
| `STEP11-SEC-03` | `apache/airflow:slim-2.10.5-python3.12` / `stokora-airflow:step11-s1` | `30 / 19` | `445 / 213` | `0` added by `psycopg2-binary==2.9.10` | **OPEN — BLOCKS CANONICAL/PROD** |
| `STEP11-SEC-04` | `apache/superset:4.1.1` / `stokora-superset:step11-s1` | `32 / 22` | `1896 / 1482` | `0` added by `psycopg2-binary==2.9.10` | **OPEN — BLOCKS CANONICAL/PROD** |
| `STEP11-SEC-05` | `stokora-api:step11-s1` | `0 / 0` | `24 / 16` | `0` new CVEs (same 16 Spark JVM CVEs) | **OPEN (EXISTING) — BLOCKS CANONICAL/PROD** |

---

## STEP 12A Remediation Update (`2026-12-09`, Trivy `0.77.0` Offline, Same `2026-12-07` DB)

| Issue ID | Updated Candidate (Dec 2026) | Before (STEP 11) | After (STEP 12A) | Verdict |
|---|---|---|---|---|
| `STEP11-SEC-01` | `prom/prometheus:v3.16.0` (`sha256:e0498764…`) | `4C / 108H` | `0C / 2H` (`1` distinct: `CVE-2026-78661`) | **OPEN — STILL BLOCKED (zero-HIGH)** |
| `STEP11-SEC-02` | `grafana/grafana:13.4.0` (`sha256:0dcf4655…`) | `9C / 143H` | `0C / 9H` (`5` distinct) | **OPEN — STILL BLOCKED (zero-HIGH)** |
| `STEP11-SEC-03` | `apache/airflow:slim-3.4.0-python3.12` (`sha256:2d3e42b9…`) | `30C / 445H` | `6C / 460H` (`6C / 297H` distinct) | **OPEN — STILL BLOCKED** |
| `STEP11-SEC-04` | `apache/superset:6.1.0` (`sha256:16b50bbe…`) | `32C / 1896H` | `21C / 876H` (`20C / 648H` distinct) | **OPEN — STILL BLOCKED** |
| `STEP11-SEC-05` | `stokora-api:step11-s1` | `0C / 24H` | `0C / 24H` (`16` distinct Spark JVM) | **OPEN (EXISTING) — BLOCKS CANONICAL/PROD** |

## REAL-DATA V2 — FreshRetailNet-LT integration (2026-12-09)

| ID | Sujet | Constat | Statut |
|---|---|---|---|
| `RD2-SEC-01` | Traitement de données réelles par le runtime Spark/API | Base `0C / 24H` (16 CVE distinctes). **2026-12-10 : remédiation par re-shading vérifié** (`infra/docker/jar-remediation/`, `docs/security/RD2_SEC_01_JAR_REMEDIATION.md`) : Guava 33.7.2, Jackson 2.18.12, JLine et Jetty retirés de `hadoop-client-runtime`. Candidats `stokora-spark:rd2-sec01-c1` (`sha256:beb98243…`) et `stokora-api:rd2-sec01-c1` (`sha256:14be02c8…`) : **`0C / 2H`**, 0 nouvelle vulnérabilité, régression synthétique identique. Résiduel : CVE-2026-2332 et CVE-2026-10050 (Jetty 11.0.24 de `spark-core`, non retirable ; aucun correctif public 11.x/9.4 ; aucun connecteur Jetty chargé, sockets en écoute sur 127.0.0.1 uniquement). `require_real_data_runtime_clearance()` lève toujours `SECURITY_BLOCKED`. Options A/B/C (acceptation de risque conditionnée, attente amont, support commercial) : décision du propriétaire. **2026-12-10 (Option D autorisée par le propriétaire) : candidat `rd2-sec01-d2` = Spark 4.2.1 + Delta 4.4.1 + Jetty 12.1.16 (re-shading vérifié de même ligne 12.1), `stokora-spark:rd2-sec01-d2` (`sha256:2b9e13ad…`) et `stokora-api:rd2-sec01-d2` (`sha256:35a7faf4…`) : `0C / 0H / 5M`, aucune suppression, régression synthétique sur digests exacts PASS** (`reports/audits/RD2_SEC_01_FINAL_REMEDIATION.md`). Aucun risque résiduel HIGH n'est accepté. Le candidat n'est pas déployé dans la pile existante. `require_real_data_runtime_clearance()` lève toujours `SECURITY_BLOCKED` : sa levée (et l'adoption de d2) reste une décision du propriétaire, à inscrire ici avec sa date. **2026-12-10 — DÉCISION DU PROPRIÉTAIRE (Omar Soubaibi) : adoption de `rd2-sec01-d2` et levée de RD2-SEC-01, conditionnées aux vérifications finales, toutes exécutées : chaîne d'approvisionnement (88/88 SHA-256 et SHA-1, 84/84 signatures cryptographiquement valides, 32 ancrées sur des KEYS d'éditeur, 52 sans ancre éditeur documentée — limite déclarée, pas d'ancre inventée ; 0 artefact non approuvé), compatibilité de rétention Delta 4.4.1 (lecture historique bornée à une session isolée après audit append-only, 14/14 + 7/7, benchmark STEP 07 identique), chaîne CDC complète isolée PASS (constat CDC-D2-01 : 4 tests d'unité in-image sans fichiers docs exclus par `.dockerignore`, non bloquant). Enregistrement : `contracts/security/runtime_clearance.json` — images exactes Spark `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7` (empreinte runtime `ebe424cd…`) et API `sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6` (`f6c38e7c…`), commit source `cb458fe`, commit de base de build `9d173ad`, scan Trivy 0.77.0 du 2026-12-10 (DB `b07b07e7…`, Java DB `d565aada…`) : `0C / 0H / 5M`, 0 suppression ; 5 MEDIUM suivies comme dette (CVE-2025-48924, CVE-2026-45205, CVE-2026-49844, CVE-2026-57914, CVE-2026-6860). `require_real_data_runtime_clearance()` conservée : elle mesure le contenu du runtime en cours d'exécution et n'autorise que ces deux empreintes ; D1, C1, step09, D2 modifié, enregistrement révoqué/absent/affaibli restent `SECURITY_BLOCKED`, et un tag `rd2-sec01-d2` posé sur une autre image est refusé (preuves : `docs/evidence/frn-real-data-execution/clearance/`). Révocable en passant `revoked` à `true`. **2026-12-11 — amendement (re-mesure, aucune nouvelle approbation) : l'empreinte v1 ne hachait que les métadonnées `RECORD` Python et ne mesurait ni la JVM ni la bibliothèque standard ; un fichier `.py` modifié dans `/opt/mlflow` restait autorisé (démontré). Schéma v2 : contenu de chaque fichier et cible de chaque lien sous `/opt`, `/usr/lib/jvm`, `/usr/lib64/python3.12` ; nouvelles empreintes des mêmes images (Spark `de31d6e6…`, API `d1f52e73…`), fichier modifié bloqué, D1/C1/step09 bloquées (preuves : `clearance/recheck_v2_20261211.txt`). Les traitements réels antérieurs ne sont pas affectés : images exactes vérifiées par ID, aucune surcharge de `/opt`.** | **CLOSED (APPROVED 2026-12-10) — runtime réel autorisé pour les seules images d2 exactes ; révocable, fail-closed** |
| `RD2-DATA-01` | Source RTS Mendeley (DOI 10.17632/27x8mjm8k4.1) | Téléchargement officiel précédent en HTTP 403 ; aucun fichier déposé manuellement au 2026-12-09 ; pas de nouvelle tentative automatisée. | **OPEN — DOWNLOAD_BLOCKED** |
| `RD2-DATA-02` | Hiérarchie FreshRetailNet-LT | La catégorie N3 `161` a deux parents N2 (`37`, `59`) et deux N1 (`13`, `23`), dans le même groupe `3`, sur 8 produits (5 + 3). Chemin complet par produit unique (0 conflit). Revérifié le 2026-12-10 (`reconcile_series_frn.py`). Signalé, non rejeté ; agréger sur le chemin complet. | OPEN (observation) |
| `RD2-DATA-03` | Normalisation des ventes | Coefficient éditeur inconnu ; aucune conversion en unités physiques, aucun D01 réel possible. | ACCEPTED LIMITATION (source) |
| `RD2-DATA-04` | Cache Arrow `load_dataset` | 3 391 352 711 o (8 fichiers `.arrow`) prouvés redondants avec les Parquet épinglés (7 869 549 + 70 000 lignes, 0 bloc divergent), supprimés le 2026-12-10 sous autorisation de la mission ; Parquet et liens du snapshot Hub conservés, SHA-256 inchangés, tests adaptateur 18/18. Re-création possible via `acquire_frn.py`. | CLOSED (2026-12-10) |
| `RD2-M5-01` | M5 | Archivé, `RIGHTS_BLOCKED`, non sélectionnable ; fichiers, importeurs, garde et preuves conservés. | CLOSED (decision applied) |
