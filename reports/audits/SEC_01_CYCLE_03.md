# SEC-01 Cycle 03: performance remediation, security closure and runtime adoption preparation

**Implementation agent:** Claude Opus (owner-designated). **Branch:** `claude/sec01-cycle03`, created from the local Cycle 02 commit `48d0699`, which the owner authorized after reviewing the diff. **State:** uncommitted, unpublished, nothing promoted, canonical `stokora-local` untouched. **Date:** 2026-12-07. **Evidence:** engineering checkout `${USERPROFILE}/Documents/STOKORA/docs/evidence/sec-01-cycle03-claude/`. It is unpublished and outside Git.

Evidence is labelled **fresh** when this agent produced it in this cycle on the exact images named below. It is labelled **retained** when it comes from Cycle 01/02 and was not repeated.

**Gates:**
* SEC-01: **PARTIAL**
* Supply-chain assurance: **FAIL** (1 CRITICAL, 130 HIGH with no clearable fix)
* Performance: **PARTIAL**
* Runtime adoption: **BLOCKED on owner**
* STEP 08: **BLOCKED**

## 1. Candidate set (fresh)

| Role | Tag | Exact image ID | Change vs Cycle 02 release |
| --- | --- | --- | --- |
| PostgreSQL | `stokora-postgres:sec01-cycle03-c1` | `sha256:493af144bb4de6ec369672e5936b87e52fa1950c6e443d0b4f9daddb3d93f871` | Fail-closed apt helper in place of the inline `apt-get update --error-on=any` |
| Kafka | `stokora-kafka:sec01-cycle03-c1` | `sha256:8b3601a67f77ffb3cbb03e46a22ad69449906d567316e809456c1446956173c7` | **Temurin 17.0.21.1 JRE** (`eclipse-temurin:17-jre-alpine@sha256:2b4113ae…`) instead of JDK 21; fail-closed apk; 548 MB (was 577 MB) |
| Connect | `stokora-connect:sec01-cycle03-c1` | `sha256:52fe12a1e9f17bc5f1094426895bc9b8f83b0687cd9d7c87a60cfbc2da63921d` | Fail-closed apk; still Temurin 21.0.12.1 |
| Spark | `stokora-spark:sec01-cycle03-c1` | `sha256:ffb9ab660cb5932d9b10326291cf92ac6072ac292d0ed3a01491ecfc99c98179` | Fail-closed apt (`--error-on=any`, closes the Cycle 02 P2 item); Spark 4.0.5 / Delta 4.0.1 / Hadoop 3.4.3 unchanged |

Build log: `builds/sec01-cycle03-c1-ids.txt`. Java versions: `builds/sec01-cycle03-c1-java.txt`. Installed package manifests per role: [`sec01-cycle03-packages/`](sec01-cycle03-packages/).

The canonical project stays on `stokora:local` (`sha256:b135920112d9…`) with 4 containers and 10 volumes. It was never started, recreated or restarted in this cycle (`ca-rotation/result.txt`, final lines; `cleanup.txt`).

## 2. Files changed (uncommitted)

| File | Change | Reason |
| --- | --- | --- |
| `infra/docker/apt-fail-closed.sh`, `infra/docker/apk-fail-closed.sh` | New. Before updating, refuse insecure or unauthenticated configuration (exit 90), HTTPS sources without a CA bundle (91), pending upgrades after upgrade (92) and `dpkg --audit` problems (93). Index fetch errors fail the build. | Uniform fail-closed package stages (brief objective 3) |
| `infra/docker/Dockerfile` | Helpers bind-mounted into the PostgreSQL, `jvm-role-base` (formerly `kafka-java`) and Spark stages. New `jre17` stage. Kafka copies the Temurin 17 JRE; Connect keeps its own JDK 21. | Fail-closed stages; PERF-02 fix |
| `infra/docker/rotate_tls.py` | New offline CA and leaf rotation tool. It writes a new CA with Key Usage/SKI/AKI, re-issues every leaf, sets keys to 0400, retires the persistent legacy truststore and keeps a private rollback copy. | Prerequisite for adoption (Cycle 02 P1) |
| `scripts/security/trivy_scan.sh`, `verify_scan.py`, `scan-expectations.json` | Discovers and scans embedded SBOMs (`trivy sbom`). The verifier fails closed when embedded discovery or scans are missing, and when an unmatched component has no recorded review. Fixed a shadowed variable bug that misreported counts, and a tab regex. | Scanner integrity (objective 4); closes the Cycle 02 "manual analyser check" P2 |
| `docs/security/SCANNER_INTEGRITY.md` | Rewritten to cover the 22 verifier checks and the embedded SBOM review | Documentation |
| `docs/runbooks/TLS_CA_ROTATION.md`, `POSTGRES_TRIXIE_MIGRATION.md` | Rehearsal results; combined migration and rotation order | Runbooks (objective 8) |
| `reports/performance/SEC_01_CYCLE_03_BASELINE.md`, `docs/standards/PERFORMANCE_ACCEPTANCE_MATRIX.md` | New baseline; matrix updated | Performance evidence |
| `reports/audits/SEC_01_CYCLE_03_FINDINGS.csv`, `sec01-cycle03-packages/`, `PRE_STEP_08_ISSUE_REGISTER.md`, `AGENTS.md`, `docs/compatibility.md` | Inventory, manifests, register and agent rules | Traceability |

## 3. Performance (fresh, details in the [baseline](../performance/SEC_01_CYCLE_03_BASELINE.md))

* **PERF-01, CDC latency: explained, no regression.**
  * Design: interleaved JDK 21 vs JDK 17 Connect, 10 + 10 trials.
  * Result: end-to-end median difference +32 ms (exact p = 0.296).
  * Cause: Debezium's 500 ms `poll.interval.ms` cycles. Confirmed causally at 100 ms: p50 100 ms, +15 % Connect CPU.
  * Not adopted. A latency budget is the owner's decision.
* **PERF-02, Kafka cold start: confirmed and mostly fixed.**
  * Mechanism: JDK 21 adds about 245 ms wall per provisioning CLI JVM, across about 15 JVMs under 1 CPU. Cold service-ready +6.27 s vs Cycle 01 (p = 0.041).
  * Fix: the broker moves to JDK 17. Candidate cold start 44.4 s, vs 43.9 s (Cycle 01) and 49.6–50.2 s (Cycle 02).
  * A +2.0 s residual remains (p = 0.115), **open**.
* **PERF-03 (new, open):** Connect `memory.peak` was 617 MiB vs 437–449 MiB in one run. Not isolated.
* Lifecycle phase +12 s, n = 1, confounded host: not attributed.

## 4. Fail-closed package stages (fresh)

`failclosed/negative_tests.sh` → `results.txt`: **15/15 PASS**.
* **Real builds with no network:** PostgreSQL, Spark and Kafka runtime stages each fail with a non-zero exit.
* **apt helper:**
  * HTTPS source without CA → 91;
  * insecure config and `trusted=yes` → 90;
  * unreachable index → 100;
  * a TLS server presenting an untrusted CA → 100, "certificate verify failed".
* **apk helper:** untrusted config → 90; plain HTTP → 91; unreachable → 1; no network → 2.
* **Positive controls:** three runs that succeed.

The first run happened while the network had intermittent Fortinet SDNS filtering. Its logs are kept (`results-run1-filtered-network.txt`) as evidence that intercepted TLS is rejected; nothing was bypassed.

## 5. Scanner integrity (fresh)

* **Scanner and database:** Trivy 0.77.0 at a pinned digest, offline. Same 2026-12-07 database snapshot as Cycle 02: DB `d4d40a3e…`, Java DB `51b6f899…`.
* **Verifier test suite:** 22/22 PASS (`scanner-integrity/verifier-tests.txt`).
  * Positive: all 4 Cycle 03 scans pass.
  * Negative: 18 cases fail as intended. They include a wrong image ID, analyser/role mismatch, a database hash mismatch, a truncated JSON, missing JAR results, empty/malformed SBOMs, log errors and warnings, and five embedded-SBOM cases.
* **Real gap found and closed.** Trivy reports PEP 770 SBOMs embedded in Python wheels (Spark: `cryptography`) only with a "Third-party SBOM" warning, and does not vulnerability-match them. They are now extracted and scanned with `trivy sbom`.
  * One generic component cannot be matched automatically: `pkg:generic/openssl@4.0.3`. It has a recorded manual review: **CVE-2026-120665 Moderate applies, fixed in 4.0.4; CVE-2026-120667 Moderate unconfirmed; no CRITICAL/HIGH.**
  * The review must be redone whenever the `cryptography` wheel changes.
* The first scan attempt failed because of a wrapper path bug (POSIX path passed to Windows Python). It is kept in `scans-attempt1-verifier-path-bug/`, fixed with `pwd -W`, and re-run.

## 6. Findings reconciliation (fresh)

| Image | CRITICAL | HIGH | Distinct C+H IDs | Integrity |
| --- | --- | --- | --- | --- |
| PostgreSQL c1 | 1 | 58 | 18 | PASS |
| Kafka c1 | 0 | 0 | 0 | PASS |
| Connect c1 | 0 | 0 | 0 | PASS |
| Spark c1 | 0 | 72 | 27 (embedded: 0) | PASS |
| **Stack** | **1** | **130** | **34** | |

* **Same set as Cycle 02.** The CVE set and occurrence count (131) are identical to the Cycle 02 release set (`findings-c02-vs-c03.txt`: no removed or new IDs). The only differences are the image-ID column.
* **Dispositions** (`SEC_01_CYCLE_03_FINDINGS.csv`):
  * 101 rows: Debian `affected`, no fix.
  * 5 rows: `fix_deferred` (`<no-dsa>`).
  * 25 rows: bundled Java with a fixed version listed. These are 16 IDs shaded inside `hadoop-client-runtime` 3.4.3, `parquet-jackson` 1.15.2 and `spark-core`/`spark-network-common`/`spark-connect` 4.0.5. None can be fixed by replacing a JAR: the code is shaded.
* **Compared with Cycle 01:** 4 new util-linux IDs (CVE-2026-76642, -78408, -78409, -78410). They come from the Trixie base and are Debian `<no-dsa>`.
* **libxml2 CVE-2026-6653 (CRITICAL):**
  * Source: `libxml2 2.12.7+dfsg+really2.9.14-2.1+deb13u3`, linked by `postgres`.
  * Status: still no Debian fix in the 2026-12-07 database. No security exception was granted.
  * The blocker is retained: rebuild when Debian ships a fix. The fail-closed build guarantees that the fix is picked up rather than skipped silently.

## 7. Spark 4.1+ feasibility (fresh, `spark41/ASSESSMENT.md`)

* **Functional probe: 8/8 PASS.** A Delta table written by Spark 4.0.5 / Delta 4.0.1 reads, time-travels and appends under Spark 4.1.2 / Delta 4.4.1; the Kafka provider loads; GX and `pyspark.ml` import. No model was fitted.
* **Security value: none.** No released combination (Spark 4.1.2, 4.2.1, 4.3.0; Hadoop 3.5.0; Parquet within the supported pin) clears the shaded HIGH findings. Spark 4.1.2 adds a shaded Netty CRITICAL in `spark-connect-client-jvm`. Delta has no Spark 4.3 artifact.
* **Decision: no upgrade.** The assessment records its recheck triggers.
* **Cleanup:** the probe image, the scratch Delta volume and the downloaded jars were removed; their hashes are kept.

## 8. CA rotation and migration rehearsal on isolated copies (fresh, `ca-rotation/`)

`rehearsal.sh` → `result.txt`: **45/45 PASS** (run 2). The setup and the checks:
* **Copies:** the canonical volumes were copied into a `stokora-c03` project. The PostgreSQL data copy is byte-identical. Fixtures were streamed container-to-container, so no private key touched the host.
* **Migration:** collation 2.36 → 2.41 per the Trixie runbook.
* **Rotation:** `rotate_tls.py` run offline.
* **New CA and leaves:** new CA fingerprint `7A:46:…`; leaves valid until 2027-03-06. Every leaf passes strict verification. Keys are 0400 and owned by their service. The legacy truststore is retired. No credential file still carries the legacy CA.
* **State preserved:**
  * system ID `7709565779775143976`;
  * slot `stokora_sales` (pgoutput, active);
  * KRaft identity;
  * Delta log.
* **Trust enforcement:**
  * Connect mTLS accepts the new operator certificate.
  * Connect rejects 5 cases: missing, old, expired, foreign-CA and old-CA clients.
  * Kafka and PostgreSQL `verify-full` reject the old CA.
* **Data continuity:**
  * Debezium resumes from stored offsets: 8 → 9, exactly one new record.
  * The Bronze checkpoint resumes with one commit; a second run is idempotent.
  * A full replay on a separate checkpoint deduplicates.
  * Earlier Delta commits stay byte-identical.
* **Rollback:** the backup set (10 volumes, each equal to canonical) runs on `stokora:local` with the legacy CA. Identity, collation 2.36 and CDC resume are verified.
* Run 1 failed one check because of a harness defect: Alpine Connect has no `openssl`. That run is kept (`connect-mtls-run1-harness-defect.txt`) and was torn down before run 2.

**Not done:** rotation of canonical credentials. That requires the owner's decision and a verified backup.

## 9. Functional regression (fresh, `runs/c1-full`, project `stokora-c03`)

All phases PASS on the exact candidate IDs:
* **Security phase:** no published ports; TLS, SASL_SSL, mTLS and ACL.
* **CDC:** 28-row non-empty snapshot. CRUD, tombstone and quarantine. Crash before and after commit, replay, and expired offsets fail closed.
* **Data quality:** all 18 contracts OK; GX 11 expectations.
* **Gold:** `6 → 4 → 6`; oracle and leakage checks.
* **Spark role test:** `qualify_role_spark.py` PASS.
* **Lifecycle:** stop, start, readiness.
* **Frozen STEP 07 parity:**
  * 783 origins / 16,443 rows / 800 scored per method.
  * Naive 0.86125 / 21.2327 %; seasonal 0.03000 / 0.7396 %; moving average 0.73806 / 18.1955 %.
  * **All 4 SHA-256 values identical**; run ID `ce12a62d…`.
* **Protected hashes:** 74 OK / 0 not OK after all Cycle 03 work (`protected-after-cycle03.txt`). The check is read-only: `:ro` mounts with `--network none`.

## 10. Docker safety and cleanup (fresh, `cleanup.txt`)

* **Canonical stack:** `stokora-local` keeps 4 containers, all `exited` on `b135920112d9`, and 10 volumes. It was never restarted.
* **Cycle 01 comparison runtime:** preserved.
* **No global prune.** Removed only the Cycle 03 probe images, the Spark 4.1.2 base pulled for the probe, the probe Delta volume and downloaded jars.
* **Result:** 0 `stokora-c03` containers or volumes remain. An unrelated unknown volume was left untouched.
* **Secrets** (Gitleaks `zricethezav/gitleaks@sha256:691af3c7…`, offline):
  * Worktree directory scan: **no leaks** (`gitleaks-cycle03-worktree.txt`).
  * Evidence directory: 6 `generic-api-key` hits, all on the public CPython release-signing fingerprint (`ENV GPG_KEY` of the official python base image) inside Trivy metadata. They were triaged as false positives with no allowlist change (`gitleaks-cycle03-evidence.txt`).
  * No file in the evidence contains `PRIVATE KEY`.
* **Other projects:** the owner's `tp_cdc` and `vestra` projects were not touched. They were a measurement confounder (see baseline §1).

## 11. Not done in this cycle (by rule or by scope)

| Item | State |
| --- | --- |
| Commit / push / GitHub publication | NOT DONE: needs owner approval |
| Canonical image adoption, canonical credential rotation | BLOCKED on owner |
| Security exceptions | NONE granted |
| Network partition, sustained backpressure and drain rate, retry storms | NOT TESTED |
| Fresh isolated Kafka outage beyond the in-suite restart | NOT TESTED |
| STEP 08, MLlib training, MLflow experiments, M5 import | NOT STARTED (forbidden) |
| Frontend | N/A (out of scope) |

## 12. Questions and answers

1. **Why was PERF-01 closed without a fix?** The controlled, interleaved experiment found no JDK effect (p = 0.296). Bytecode and JMX show the latency comes from Debezium's 500 ms poll timers. The 100 ms setting proves the mechanism. Lowering it costs CPU and needs a latency budget, and setting that budget is the owner's decision, not the agent's.
2. **Why move Kafka, and not Connect, to JDK 17?** Kafka's cold start is dominated by short-lived CLI JVMs, where JDK 21 is measurably slower (about +245 ms each, about 17 %). Connect is a long-running JVM with no measured JDK effect, so changing it would add risk without benefit.
3. **Do the fail-closed helpers just repeat `--error-on=any`?** No. They also reject insecure apt/apk configuration, HTTPS sources without trust, plain HTTP apk repositories, unapplied upgrades and a broken dpkg state. Each condition has a negative test with an exact exit code.
4. **Why is the HIGH count unchanged when Spark 4.1 exists?** The remaining Java findings are shaded inside Hadoop, Parquet and Spark JARs. No released upstream set removes them: 4.1.2 even adds a CRITICAL. The Debian findings have no vendor fix. The count is reported as is, not suppressed.
5. **Is the CA rotation ready for canonical use?** It is rehearsed (45/45), including rollback, on byte-identical copies. Canonical use still needs the owner's approval, a fresh verified backup and a maintenance window, as the runbook states.
6. **Why trust these scans?** Every scan passes a verifier whose negative tests prove that it detects wrong images, analyser gaps, database tampering, truncated output, silent warnings and unreviewed embedded components.

## 13. Decision

The candidate set is functionally equivalent to the Cycle 02 release, with frozen parity identical. It is faster to cold-start Kafka and builds fail closed. It is **not adoptable as secure**, because the supply-chain gate remains FAIL on upstream findings. Adoption, the latency budget and canonical rotation are owner decisions. **SEC-01 PARTIAL; STEP 08 BLOCKED.**
