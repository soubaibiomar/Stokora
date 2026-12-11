# SEC-01 Cycle 02: role-specific runtime, remediation and qualification

**Implementation agent:** Claude Opus (owner-designated from Cycle 02 onward). **Branch:** `claude/sec01-cycle02`, created from the local Cycle 01 commit `a60913a30bf9c98f5b7c2d3be0b26ac602dd532c`, which sits on the published start `7fd0c1194ecf45ef7b26ee5215b09948fe16b630`. **State:** uncommitted, unpublished, nothing promoted. **Date:** 2026-12-07. **Evidence:** engineering checkout `${USERPROFILE}/Documents/STOKORA/docs/evidence/sec-01-cycle02-claude/` (unpublished; it holds multi-GB scanner databases).

Evidence is labelled **fresh** when it was produced in this cycle by this agent on the exact images named below. It is labelled **retained** when it comes from earlier runs and was not repeated. Earlier Cycle 02 preparation by another agent (r2–r4 images, `docs/evidence/sec-01-cycle02/`) is treated as reviewed input only. Its uncommitted diff was snapshotted before any change (`inherited-uncommitted.patch`, SHA-256 `fb6489fb…`).

## 1. Release set

| Role | Tag | Exact image ID | Base and runtime | Size |
| --- | --- | --- | --- | --- |
| PostgreSQL | `stokora-postgres:sec01-cycle02-r6` | `sha256:e52ab15fe3f16e5af44f3ef525c7021a8d980e587485475b6ca5b342788780f6` | `postgres:16.16-trixie@sha256:e8a79607…`, Debian 13.8, glibc 2.41, CPython 3.13.18 (launcher and schema subset only) | 726 MB |
| Kafka | `stokora-kafka:sec01-cycle02-r3` | `sha256:e2f14dc4488c3e747e350596755fd38f0a21d25143f9bf752bf8c332d69988dc` | Alpine 3.24, Apache Kafka 4.3.2, JDK 21 | 577 MB |
| Connect | `stokora-connect:sec01-cycle02-r3` | `sha256:58d47f089224121cb0782ff9eaa6c8bb7f08f01949cefa7b9312b8753843845a` | Alpine 3.24, Connect 4.3.2, Debezium PostgreSQL 3.7.1, JDK 21 | 599 MB |
| Spark | `stokora-spark:sec01-cycle02-r6` | `sha256:0660591bef8e4a207a172d16477ecd49775e493c6653b908177d18574dd581de` | `python:3.13.18-slim-trixie@sha256:e123d4…`, Spark 4.0.5, Delta 4.0.1, Hadoop 3.4.3, in-memory catalog | 1,952 MB |

All four run in one Compose project (`stokora-local`, `infra/compose/local.yml`). The project keeps the canonical container names, internal networks, no published ports, read-only roots, the existing volume layout, the role UIDs and the resource limits. Kafka and Connect are carried unchanged from the reviewed r3 build, which scans clean. PostgreSQL and Spark were rebuilt in this cycle.

**Source binding (fresh).** The application files in the PostgreSQL r6 and Spark images are byte-identical to the worktree (`r5-source-binding.txt`, `r6-source-binding.txt`). On the containerd image store the image ID is a manifest-list digest that includes a provenance attestation. A fully cached rebuild can therefore change the ID without changing content. The IDs above are the ones that were scanned and qualified.

## 2. Changes made in this cycle

| File | Change | Reason |
| --- | --- | --- |
| `infra/docker/Dockerfile`, `postgres-python`, `postgres-runtime` | PostgreSQL 16.16 moves from Bookworm to Trixie (same major/minor, same on-disk format). Signed Debian upgrade with **`apt-get update --error-on=any`**. GnuPG purged. pip, ensurepip, tkinter, idlelib and turtledemo removed from the copied CPython. | Removes SQLite CVE-2025-7458, the zlib/MiniZip row, the 56 Kerberos HIGH findings and the pip/setuptools findings. |
| same, `spark-bundle` | Removes the Hive metastore/CLI/JDBC/Thrift server, libthrift, DataNucleus, ZooKeeper, Curator, JLine 2/3 and Derby. `rm` without `-f`, so name drift fails the build. Checksummed patch updates: Jackson 2.18.6 → 2.18.12 (6 JARs), snappy-java 1.1.10.7 → 1.1.10.12, Guava 33.4.0 → 33.7.2-jre, lz4-java 1.8.0 → `at.yawk.lz4` 1.11.4 (byte-identical to the JAR Kafka 4.3.2 ships). | Derby CVE-2022-46337 and unused attack surface. Supported same-line fixes. |
| same, `spark-runtime` | `apt-get upgrade`; pip removed. | Applies Debian fixes; removes build tooling. |
| `tests/integration/lambda/qualify_role_spark.py` | Asserts the JAR inventory (no Hive/Thrift/ZooKeeper/Curator/JLine/Derby; only Jackson 2.18.12, snappy 1.1.10.12, Guava 33.7.2, lz4 1.11.4), that pip is absent, and that the removed classes cannot be loaded. Exercises the codecs: JVM Jackson version, lz4 and Guava class origins, an lz4 shuffle, a broadcast join and a snappy Parquet round-trip. | Regression proof for each removal and update. |
| `docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md` | New. Collation migration and rollback procedure with rehearsal evidence. | glibc 2.36 → 2.41 changes the collation version. |
| `docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md`, `PERFORMANCE_ACCEPTANCE_MATRIX.md` | New permanent standard and matrix. | Brief §13 and §19. |
| `reports/performance/SEC_01_CYCLE_02_BASELINE.md` | New before/after measurements. | Brief §14. |
| `reports/audits/SEC_01_CYCLE_02_FINDINGS.csv` | New per-finding CRITICAL/HIGH inventory with dispositions (131 rows). | Brief §11. |
| `AGENTS.md`, `PRE_STEP_08_ISSUE_REGISTER.md`, `DOCKER_LIFECYCLE_GUIDE.md` | Agent designation, standards, future frontend directive, `claude/` branches, Cycle 02 security status, Trixie PostgreSQL note. | Brief §19, §20, §22. |

The reviewed inherited changes are kept: the role-specific Compose targets, `service.py` (CA keyUsage/SKI/AKI and a Connect truststore built at start-up in `/run/stokora-connect`), and `spark-gx.lock` (cp313 hashes).

## 3. Scanner integrity (fresh)

* Scanner `aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36` (0.77.0). It runs offline (`--network none`, `--skip-db-update`, `--skip-java-db-update`, `--offline-scan`, `--pkg-types os,library`) with read-only database mounts. Vulnerability, Java and SBOM analysis are produced per exact image ID.
* Two complete snapshots, each used for **every** image including the baseline:
  * 2026-12-03: vulnerability DB schema 2, `UpdatedAt 2026-12-03T13:06Z`, SHA-256 `d3401e12…`; Java DB schema 1, `UpdatedAt 2026-12-03T01:02Z`, `c5cf0dec…`.
  * 2026-12-07: vulnerability DB `UpdatedAt 2026-12-07T07:04Z`, SHA-256 `d4d40a3e103d8f169f314683b5fbf7f550ce00afa0826e98d213fc92827ea9dc`; Java DB `UpdatedAt 2026-12-07T01:00Z`, `51b6f8995ea63c2f9385a7f363ec8cbe9f57de5a8395cbe1ab1af2597c309aa2`.
* **Truncation guard.** Each database file's SHA-256 is recorded before use (`db-20261207.sha256`). `scan.sh` prints each scan's analyser result types (Debian/Alpine, JAR, Python). These were reviewed for every image: each image reports the analysers its content requires (§4). The 20 final scan and SBOM logs (5 images × 2 databases) contain no ERROR, FATAL or panic line. Every scan has a CycloneDX SBOM whose component count and SHA-256 are recorded. The type check is a review step, not yet an automated failure. Automating it is listed under matrix G2's follow-up.
* **Baseline recheck.** A rebuild of the Cycle 01 Dockerfile (`stokora:sec01-cycle01-rebuild`, `be92f2dd…`) reproduces the retained Cycle 01 result exactly under the 2026-12-03 DB: the same 160 CRITICAL/HIGH rows (4/156), 67 IDs and 770 SBOM components. The original Cycle 01 image no longer exists locally.

## 4. Results per image and stack-wide

| Image | DB 2026-12-03: C / H / distinct IDs | DB 2026-12-07: C / H / distinct IDs | SBOM components | Analysers |
| --- | --- | --- | --- | --- |
| PostgreSQL r6 | 1 / 64 / 20 | **1 / 58 / 18** | 138 | debian, python-pkg |
| Kafka r3 | 0 / 0 / 0 | **0 / 0 / 0** | 146 | alpine, jar |
| Connect r3 | 0 / 0 / 0 | **0 / 0 / 0** | 154 | alpine, jar |
| Spark r6 | 0 / 78 / 29 | **0 / 72 / 27** | 528 | debian, jar, python-pkg |
| **Release stack** | **1 / 142 / 36** (13 IDs in more than one image) | **1 / 130 / 34** (11 IDs in more than one image) | — | — |
| Cycle 01 single image (same DB) | 4 / 156 / 67 | 4 / 147 / 66 | 770 | debian, jar, python-pkg |

**Like-for-like reading.** Occurrence totals are not comparable between one shared image and four role images: a package present in two roles counts twice. Distinct advisory IDs under the same database are the comparable measure. Under that measure the stack carries **34 vs 66** distinct IDs (−49 %), and CRITICAL findings fall from 4 to 1. The HIGH occurrence total also falls (130 vs 147) despite the duplication.

**Removed IDs (DB 2026-12-07, 36):** CVE-2022-46337, CVE-2023-2953, CVE-2023-45853, CVE-2025-12183, CVE-2025-6020, CVE-2025-66566, CVE-2025-7458, CVE-2026-106451, CVE-2026-107364, CVE-2026-108106, CVE-2026-112315 to -112323 (9), CVE-2026-11822, CVE-2026-11824, CVE-2026-118380, CVE-2026-119079, CVE-2026-124851, CVE-2026-23949, CVE-2026-24049, CVE-2026-24281, CVE-2026-24308, CVE-2026-41992, CVE-2026-43869, CVE-2026-43871, CVE-2026-53613, CVE-2026-71199, CVE-2026-71200, CVE-2026-85091, CVE-2026-93451.

**Newly introduced IDs (4):** CVE-2026-76642, CVE-2026-78408, CVE-2026-78409 and CVE-2026-78410. All four are in Debian Trixie util-linux (`bsdutils`, `libblkid1`, `libmount1`, `libsmartcols1` and related), with no Debian fix. Under the 2026-12-03 DB two further new IDs appear, CVE-2026-107494 and CVE-2026-124709 (Trixie OpenSSL). They are absent under 2026-12-07 because OpenSSL 3.5.10 is installed in both PostgreSQL r6 and Spark r6.

### 4.1 Defect found and fixed during qualification: the PostgreSQL r5 image was never patched

The r5 PostgreSQL stage rewrote the Debian sources to HTTPS. The `postgres:16.16-trixie` base has no CA bundle, so every index fetch failed certificate verification. `apt-get update` treats fetch failures as warnings, so `apt-get -y upgrade` then reported `0 upgraded` and the build succeeded (`builds/postgres-r6.txt`, first attempt). The fault was found because the Spark image, built 12 minutes later, carried `libzstd1 1.5.7+dfsg-1+deb13u1` and OpenSSL 3.5.10 while PostgreSQL did not.

**Fix.** Keep Debian's HTTP mirrors. Integrity comes from the signed `InRelease` verified against the archive keyring, not from transport TLS. Add `--error-on=any`, so any future fetch failure fails the build. The r6 build then upgraded 7 packages (`libssl3t64`, `openssl`, `openssl-provider-legacy`, `libzstd1`, `zstd`, `login.defs`, `passwd`). glibc is unchanged (2.41-12+deb13u5), so the collation rehearsals remain valid.

The Spark stage's HTTPS sources work, because that base has `ca-certificates`, and its build log shows real upgrades. Adding `--error-on=any` there is queued for its next rebuild (matrix G2).

## 5. The four named CRITICAL findings

| Advisory | Cycle 01 location | Release-set status | Evidence |
| --- | --- | --- | --- |
| **CVE-2022-46337**, Apache Derby 10.16.1.1 | Spark JARs | **Removed.** Derby, the Hive metastore, Thrift and DataNucleus are absent. The catalog is in-memory. | The role test asserts no `derby*.jar` and that `HiveConf` and `TBase` cannot be loaded. SQL catalog create/show/drop and Delta create/query pass. No STOKORA path uses a persistent Hive catalog. A future persistent catalog needs a separate qualification, without Derby 10.16 on Java 17. |
| **CVE-2026-6653**, libxml2 | PostgreSQL (Bookworm `2.9.14+dfsg-1.3~deb12u6`) | **Open.** Trixie `2.12.7+dfsg+really2.9.14-2.1+deb13u3` is still listed as affected with no fixed version. `libxml2` is linked by the `postgres` binary (XML type), so it cannot be removed without a custom PostgreSQL build. | Raw finding retained. Not suppressed, no waiver. |
| **CVE-2025-7458**, SQLite | PostgreSQL and Spark (Bookworm `3.40.1`) | **Removed.** Trixie `3.46.1-7+deb13u2` in both images. Spark CPython links it (`sqlite3.sqlite_version` 3.46.1, asserted ≥ 3.42). | Role test, native linkage |
| **CVE-2023-45853**, zlib/MiniZip | PostgreSQL (Bookworm `zlib1g`) | **Not reported** for any release image. The Trixie zlib package is not flagged. | The raw Cycle 01 finding stays in the Cycle 01 evidence. No suppression or waiver was used to remove it. |

## 6. Remaining HIGH findings

[`SEC_01_CYCLE_02_FINDINGS.csv`](SEC_01_CYCLE_02_FINDINGS.csv) lists every CRITICAL/HIGH row under the 2026-12-07 DB: 131 rows, with image, CVE, package, installed and fixed version, location, baseline membership, runtime necessity, remediation and status.

| Group | Rows | Disposition |
| --- | --- | --- |
| Debian Trixie base packages: util-linux, ncurses, systemd libraries, libacl, perl-base, SQLite, libxml2 (PostgreSQL 59, Spark 47) | 106 | **No vendor fix.** These are Debian-essential or linked libraries. Rebuild when Debian publishes fixes; the build now fails rather than silently skipping updates. |
| Shaded copies in `hadoop-client-runtime-3.4.3` (Jackson 2.12.7, Jetty 9.4.57, Guava 33.4.8, JLine 3.9.0) | 13 | **Upstream shaded.** These cannot be patched in place. Hadoop 3.5.0 exists (minor upgrade). |
| Shaded Jackson 2.18.1 in `parquet-jackson-1.15.2` | 8 | **Upstream shaded.** Parquet 1.16+ arrives with a Spark/Delta upgrade. |
| Shaded Jetty 11.0.24 and Guava 33.4.0 in `spark-core`, `spark-connect` and `spark-network-common` 4.0.5 | 4 | **Upstream shaded.** Spark 4.0.5 is the last 4.0.x patch. Removal requires Spark 4.1+ with a matching Delta and full frozen-parity requalification. |

The standalone Guava and lz4 JARs were the only Java findings that a supported in-place update could fix, and both were fixed. The SBOM shows that the scanner sees the new artifacts (`at.yawk.lz4:lz4-java@1.11.4`, `guava@33.7.2-jre`), so the drop is a fix and not a detection gap. The lz4 clearance rests on the upstream advisories, which name fork releases ≤ 1.11.4 as fixed. The same JAR is in Kafka 4.3.2.

## 7. Functional and security regression (fresh, release set, project `stokora-c02r7`)

Driver `run_suite.sh`, all phases rc = 0 (`runs/r7/`):

| Area | Result |
| --- | --- |
| Clean start | Four healthy services; no published ports; read-only roots; volumes scoped to the isolated project |
| Security | PostgreSQL TLS 1.3 with bad-password and plaintext rejection; Kafka SASL_SSL with ACL denials; Connect mTLS with and without certificate; PKCS12 truststore with exactly the CA; least-privilege mounts |
| CDC | Non-empty 28-row Debezium snapshot (two tenants, exact keys, quantities and LSNs); INSERT/UPDATE/DELETE, tombstone, malformed-event quarantine; 34 receipts / 32 unique events |
| Crash and replay | Competing writer denied; pre-commit crash leaves version zero with no acknowledgement; post-commit crash then replay preserves Delta log bytes; Connect worker crash recovered |
| Retention | Watermark 33 vs checkpoint 28 fails closed |
| Gold | 18 contract tests OK; calendar 6 → 4 → 6; 11 GX expectations; tenant isolation; independent CDC-to-forecast oracle (21 issued, 6 scored per method, errors 27/34/37); temporal leakage suite |
| Frozen STEP 07 | Run `ce12a62d…`: features 783 `9c25b92a…`, forecasts 16,443 `3ed2d8ba…`, labels 783 `31fa84e3…`, coverage 16,443 `c8f57cbd…` (fresh = expected = archived). 800 scored per method. Naive MAE 0.86125 / WAPE 21.2327 %, seasonal naive 0.03000 / 0.7396 %, moving average 0.73806 / 18.1955 %. |
| Lifecycle | Repeated start, stop/start ×3: IDs, slot, KRaft identity and Delta logs preserved; generator and idempotent replay |
| Spark role test | PASS (`spark-role-test.txt`): Python 3.13.18, Expat 2.9.0, SQLite 3.46.1, GX 1.19.0, Jackson 2.18.12, Guava 33.7.2, lz4 1.11.4 (shuffle and broadcast), snappy Parquet |

The same suite also passed on r5 and r6, which differ only in the PostgreSQL and Spark images, and on the Cycle 01 baseline without the security phase.

## 8. Credential and storage compatibility (fresh)

* **UIDs and GIDs** are identical across bases: postgres 999:999, ssl-cert 101, broker 1000, connector 1001, reader 1003. File ownership and mount modes are asserted by the security phase. The Spark job users jobs 1002 and forecast 1004 are created by the Spark image; the offline forecast role test runs as `forecast`.
* **PostgreSQL collation migration.** Rehearsed on read-only copies of the canonical `stokora-local_pg` (system ID 7709565779775143976, 4 events) and the inherited r4 qualify state (7715137643136241690, 32 events). Under glibc 2.41, 510 B-tree indexes pass `bt_index_parent_check(heapallindexed)` before and after `REINDEX` and the collation refresh. Each database takes ≤ 0.08 s. The slot is preserved and no warning appears after restart. See the [runbook](../../docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md).
* **Upgrade rehearsal** onto the release set (`runs/upgrade/`). All ten inherited qualify volumes were copied through read-only mounts, and every copy is SHA-256-identical to its source. The PostgreSQL copy was migrated, then the whole stack started healthy in 42 s. System ID, slot, KRaft `meta.properties` hash and Delta log hash are unchanged, and the collation version reads 2.41. A new insert produced **exactly one** new Kafka record from stored offsets (42 → 43), with no re-snapshot.
* **Legacy CA (open).** The canonical credentials use a CA without the Key Usage extension. Python 3.13's strict X.509 verification correctly rejects it. Adopting Cycle 02 on canonical state therefore requires a CA rotation, rehearsed on copies, that preserves identities, slot and offsets. That rehearsal has not been done.

## 9. Integrity, secrets and environment (fresh)

* **Protected hashes:** 74/0 before (`protected-before.txt`) and 74/0 after all qualification (`protected-after.txt`). The check is read-only.
* **Gitleaks** `zricethezav/gitleaks@sha256:691af3c7…`: no leaks in the worktree directory (~544 KB) or in the 7 branch commits (`main..claude/sec01-cycle02`).
* **Canonical Docker state.** `stokora-postgres/kafka/connect/spark` remain Exited (0) on `stokora:local` (`b135920112d9`); they were never started, recreated or modified. Qualification used only disposable `stokora-c02*` projects and volumes. No global prune was run.

## 10. Performance and reliability

See the [Cycle 02 baseline](../performance/SEC_01_CYCLE_02_BASELINE.md) and the [acceptance matrix](../../docs/standards/PERFORMANCE_ACCEPTANCE_MATRIX.md). Phase durations, warm restarts, memory and the frozen forecast job show no regression. Two regressions remain open:

* **PERF-01:** CDC median latency is up by about 130–245 ms. It is localised to the Debezium → Kafka producer segment inside Connect; the root cause is unproven.
* **PERF-02:** Kafka cold start is about 6 s slower, against a single-sample baseline.

The performance gate is **PARTIAL**.

## 11. Decision

| Gate | Status |
| --- | --- |
| Functional | **PASS** (release set, fresh) |
| Reliability | **PASS** for the exercised scenarios; partition and saturation NOT TESTED |
| Performance | **PARTIAL** (PERF-01, PERF-02) |
| Security / supply chain | **FAIL** on threshold: 1 CRITICAL (CVE-2026-6653, no vendor fix) and 130 HIGH remain |

**SEC-01: PARTIAL.** **STEP 08: BLOCKED.** No waiver, suppression, promotion or adoption was made. The release set is qualified on isolated synthetic and copied state only.

**Owner decisions required:**
1. Whether to adopt the release set on canonical state. Adoption requires the CA rotation rehearsal and the collation runbook.
2. How to treat the unfixed libxml2 CRITICAL under the security policy.
3. Whether to accept or remediate PERF-01 and PERF-02.

**Smallest next implementation task:** isolate PERF-01. Run the release-set Connect role on JDK 17 vs JDK 21 with identical configuration in a disposable project, and repeat the randomized CDC probe (n ≥ 40 per arm). This turns the open regression into a measured cause before any tuning. In parallel, keep the Trixie libxml2 tracker under watch; the now-failing apt step makes the PostgreSQL rebuild a one-command change once Debian ships the fix.
