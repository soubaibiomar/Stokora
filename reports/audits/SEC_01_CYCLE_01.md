# STOKORA — SEC-01 Security Remediation · Cycle 01 (Supported Dependency Updates)

**Date:** 2026-12-03  
**Branch:** `gemini/sec01-cycle01`  
**Starting Git commit:** `7fd0c1194ecf45ef7b26ee5215b09948fe16b630` (`origin/main`)  
**Verdict:** **SEC-01 PARTIAL · Supply-chain assurance FAIL · STEP 08 BLOCKED (including synthetic mode)**

Cycle 01 built, scanned, generated a CycloneDX SBOM for, and ran full end-to-end functional + frozen-benchmark regressions on an isolated candidate image (`stokora:sec01-cycle01`, `sha256:3c8649186b6a349ca45e31125e1f3ede14ddf6fc71e9a8f5fb290cd68f106e03`). It reduced scanner findings from **11 CRITICAL / 225 HIGH** (deployed `b135920112d9`, retained Nov 18 scan) and **10 CRITICAL / 195 HIGH** (previous unpromoted candidate `165590623166`, fresh Dec 3 Trivy 0.77.0 scan) down to **4 CRITICAL / 156 HIGH** (67 distinct C/H CVEs), resolving **6 CRITICAL occurrences (5 distinct CRITICAL CVEs)** and **39 net HIGH occurrences (22 distinct HIGH CVEs)** with **0 newly introduced vulnerabilities**. All mandatory regressions and bit-for-bit frozen STEP 07 forecasting parity passed. The canonical `stokora-local` runtime remains untouched on `stokora:local` (`b135920112d9`) pending owner authorization.

---

## 1. Execution Environment & Scanner Provenance

- **Host OS / Engine:** Windows host with Docker Desktop Engine `29.9.3` (Linux `amd64` containers, Compose v2).
- **Workspaces:** Original engineering checkout preserved untouched at `STOKORA` (`main` at `a304005`); isolated Cycle 01 worktree created on dedicated branch `gemini/sec01-cycle01` from published commit `7fd0c1194ecf45ef7b26ee5215b09948fe16b630`.
- **Vulnerability Scanner:** `aquasec/trivy:latest` — Trivy **0.77.0** (`sha256:6c905f47039c...`).
  - **Vulnerability DB v2:** `UpdatedAt: 2026-12-03 13:06:23 UTC`
  - **Java DB v1:** `UpdatedAt: 2026-12-03 01:02:28 UTC`
  - Coverage: Debian 12.15 OS packages (`pkg_num=155`), JAR (`java-db` intact), and Python packages (`python-pkg`).
- **Secret Scanner:** `zricethezav/gitleaks:v8.30.1` (`--no-banner`).
- **CycloneDX SBOM (`stokora:sec01-cycle01`):** 770 components, `sha256:a5710b2dd07f66ce8fde4c43a7951a5f95fbb0edbed425a897f11c8d890039f2` (generated with Trivy 0.77.0 `--format cyclonedx`).

---

## 2. Image Comparison (Fresh Same-DB vs Retained Evidence)

| Image / Role | Exact Image ID / Digest | Evidence Type | Scanner & DB | Critical | High | Distinct C/H CVEs |
|---|---|---|---|---:|---:|---:|
| Deployed `stokora:local` (active 4 containers) | `sha256:b135920112d909624c3a4370213afa1c68ba6351ef4a347196ba641f4c638e93` | Retained (2026-11-18) | Trivy 0.76 | 11 | 225 | 119 |
| Previous unpromoted candidate `stokora:gate-snapshot-fixed` | `sha256:165590623166af8667b0894a16ab06a2a967dcffa2a680e91fa291c2badb3bd4` | Retained (2026-11-18) | Trivy 0.76 | 10 | 200 | 93 |
| Previous unpromoted candidate `stokora:gate-snapshot-fixed` | `sha256:165590623166af8667b0894a16ab06a2a967dcffa2a680e91fa291c2badb3bd4` | **Fresh (2026-12-03)** | Trivy 0.77.0 (DB 2026-12-03) | **10** | **195** | **94** (9C / 85H) |
| **Cycle 01 candidate `stokora:sec01-cycle01`** | **`sha256:3c8649186b6a349ca45e31125e1f3ede14ddf6fc71e9a8f5fb290cd68f106e03`** | **Fresh (2026-12-03)** | Trivy 0.77.0 (DB 2026-12-03) | **4** | **156** | **67** (4C / 63H) |

---

## 3. Supported Dependency Updates & Qualified Omissions Implemented

All artifacts were fetched from Maven Central with verified SHA-1 matches against upstream `.sha1` files and pinned via `ADD --chmod=0444 --checksum=sha256:...` in `infra/docker/Dockerfile`:

1. **Apache Hadoop 3.4.1 → 3.4.3** (coherent client pair, same 3.4.x maintenance line):
   - Removed `hadoop-client-api-3.4.1.jar`, `hadoop-client-runtime-3.4.1.jar`.
   - Added `hadoop-client-api-3.4.3.jar` (`sha256:6443332781f26a7199009d9517cd1eb013fbf54ca1c9759a2a9e487542b1d52a`) and `hadoop-client-runtime-3.4.3.jar` (`sha256:bd20267b0555766ae84697dd888f074ca326d8e2ec3c0008928a6ac2966c67de`).
   - POM dependency diff vs 3.4.1: identical (`snappy-java`, `slf4j-api`, `jsr305`, optional `reload4j`; `commons-logging` 1.2 → 1.3.0 bridged by Spark's `jcl-over-slf4j-2.0.16.jar`).
   - Verified relocated Avro inside `hadoop-client-runtime-3.4.3.jar`: `org.apache.avro:avro` `1.11.4` (`org.apache.hadoop.shaded.org.apache.avro.Schema` loaded cleanly on Java 17 / Spark 4.0.5 / Delta 4.0.1).
   - **Resolved:** `CVE-2024-47561` (CRITICAL, Avro 1.9.2), `CVE-2023-39410` (HIGH, Avro 1.9.2), `CVE-2025-48734` (HIGH, `commons-beanutils 1.9.4`).
   - **Retained inside Hadoop 3.4.3 bundle (0 new CVEs):** 13 pre-existing HIGH occurrences (shaded Jackson `2.12.7`/`2.12.7.1`, Guava `33.4.8-jre`, Jetty `9.4.57.v20241219`, JLine `3.9.0`) that were already present in `hadoop-client-runtime-3.4.1.jar`.

2. **Bouncy Castle `bcprov-jdk18on` 1.80 → 1.87** (sole BC artifact in image; 0 transitive dependencies):
   - Full filesystem scan confirmed `/opt/spark/jars/bcprov-jdk18on-1.80.jar` was the only Bouncy Castle JAR present (no `bcpkix` or `bcutil` installed, avoiding mixed-family risk).
   - Selected `1.87` (official Nov 11, 2026 release, `sha256:12d2d3dd82a9ec15e92ec7c7943ee64f6097c6dc12c07e984f1693b77565b9aa`) over `1.85` because `1.85.2`, `1.86`, and `1.87` fix additional regressions and 18+ CVEs while keeping 0 transitive dependencies and full Java 17 compatibility.
   - Verified `BouncyCastleProvider` (`BC 1.87`), SHA-256 JCA operation, PostgreSQL TLS 1.3, Kafka SASL_SSL, and Connect mTLS interoperability.
   - **Resolved:** `CVE-2025-14813` (CRITICAL), `CVE-2026-8763` (CRITICAL), `CVE-2026-13506` (HIGH).

3. **Netty 4.1.118.Final → 4.1.141.Final** (complete aligned 21-JAR 4.1.x family):
   - Replaced all 21 `netty-*-4.1.118.Final*.jar` artifacts with their exact `4.1.141.Final` counterparts pinned by SHA-256 (maintaining binary compatibility within the Netty 4.1.x line alongside `netty-tcnative 2.0.70.Final` and Arrow `18.1.0`).
   - Verified via `io.netty.util.Version.identify()` that all 18 loaded Netty modules resolve uniformly to `4.1.141.Final`.
   - **Resolved:** `CVE-2026-75595` (CRITICAL, direct `netty-handler`) and 14 distinct Netty HIGH CVEs (`CVE-2025-55163`, `CVE-2026-33870`, `CVE-2026-33871`, `CVE-2026-42579`, `CVE-2026-42583`, `CVE-2026-42584`, `CVE-2026-42587`, `CVE-2026-44249`, `CVE-2026-45416`, `CVE-2026-45674`, `CVE-2026-47691`, `CVE-2026-50010`, `CVE-2026-56745`, `CVE-2026-56819`, `CVE-2026-59901`).

4. **Qualified Omission of Unused Optional Spark Tooling (`/opt/spark/examples`, `/opt/spark/jars/connect-repl`):**
   - Codebase search confirmed 0 references in `pipelines/`, `infra/`, `tests/`, or `scripts/` to Spark examples or Spark Connect REPL.
   - **Resolved:** `CVE-2019-10202` (CRITICAL) and `CVE-2019-10172` (HIGH) in `/opt/spark/examples/jars/jackson-mapper-asl-1.9.13.jar`; second occurrence of `CVE-2026-75595` (CRITICAL) plus 15+ relocated HIGH occurrences in `/opt/spark/jars/connect-repl/spark-connect-client-jvm_2.13-4.0.5.jar`.

5. **Gosu Removal (retained from `7fd0c11` `Dockerfile`):**
   - `/usr/local/bin/gosu` remains removed (`service.py` launches processes under their dedicated service UIDs directly), keeping `CVE-2025-68121` (CRITICAL) and 25 Gosu HIGH occurrences absent relative to deployed `stokora:local`.

---

## 4. Updated Critical & Lifecycle Remediation Register

| CVE | Component | Installed version | Fixed version | Applicability | Compatibility | Remediation | Verification | Status |
|---|---|---|---|---|---|---|---|---|
| `CVE-2025-68121` | Go stdlib (`/usr/local/bin/gosu`) | Absent in `sec01-cycle01` (`v1.24.6` in deployed `b135920112d9`) | Go `1.24.13` / `1.25.7` or removal | Confirmed applicable in deployed image; absent in candidate | Full (`service.py` selects UIDs directly) | Removed `/usr/local/bin/gosu` | Fresh Trivy 0.77.0 scan + 4-service startup | **Fixed** (in candidate) |
| `CVE-2024-47561` | Relocated `org.apache.avro:avro` in `hadoop-client-runtime` | `1.11.4` via Hadoop `3.4.3` (was `1.9.2` in Hadoop `3.4.1`) | Avro `1.11.4` (Hadoop `3.4.3`) | Local Delta uses Hadoop I/O; parser invocation unverified | Full with Spark 4.0.5 / Delta 4.0.1 / Java 17 | Upgraded coherent Hadoop `3.4.1 → 3.4.3` pair | Trivy 0.77.0 + `VersionInfo` + Delta/CDC/forecast suite | **Fixed** (in candidate) |
| `CVE-2025-14813` | `org.bouncycastle:bcprov-jdk18on` | `1.87` (was `1.80`) | `1.80.2`, `1.81.1`, `1.84` | JAR on Spark classpath; SunJSSE handles tested TLS | Full (0 transitive deps, sole BC JAR) | Upgraded `bcprov-jdk18on` `1.80 → 1.87` | Trivy 0.77.0 + `BC 1.87` JCA + TLS/SASL_SSL/mTLS | **Fixed** (in candidate) |
| `CVE-2026-8763` | `org.bouncycastle:bcprov-jdk18on` | `1.87` (was `1.80`) | `1.85` | JAR on Spark classpath; direct PKIX caller unverified | Full (0 transitive deps, sole BC JAR) | Upgraded `bcprov-jdk18on` `1.80 → 1.87` | Trivy 0.77.0 + `BC 1.87` JCA + TLS/SASL_SSL/mTLS | **Fixed** (in candidate) |
| `CVE-2026-75595` | Direct `io.netty:netty-handler` | `4.1.141.Final` (was `4.1.118.Final`) | `4.1.137.Final` / `4.2.17.Final` | Class resolved by Spark loader; no SNI-routed mTLS endpoint | Full binary compatibility within Netty 4.1.x | Upgraded all 21 Netty JARs `4.1.118.Final → 4.1.141.Final` | Trivy 0.77.0 + `Version.identify()` + Spark/Kafka/Connect | **Fixed** (in candidate) |
| `CVE-2026-75595` | Relocated `io.netty:netty-handler` in `connect-repl` | Removed (was `4.1.118.Final` in `spark-connect-client-jvm_2.13-4.0.5.jar`) | `4.1.137.Final` / `4.2.17.Final` or omission | Optional REPL unused in STOKORA | Full (0 references in repo) | Qualified omission of `/opt/spark/jars/connect-repl` | Trivy 0.77.0 + full regression suite | **Fixed** (in candidate) |
| `CVE-2019-10202` | `org.codehaus.jackson:jackson-mapper-asl` in `/opt/spark/examples` | Removed (was `1.9.13`) | None (Jackson 1.x EOL) | Optional examples unused in STOKORA | Full (0 references in repo) | Qualified omission of `/opt/spark/examples` | Trivy 0.77.0 + full regression suite | **Fixed** (in candidate) |
| `CVE-2022-46337` | `org.apache.derby:derby` | `10.16.1.1` | `10.17.1.0` (Java 21 required; Derby retired) | Embedded class present; in-memory catalog, no LDAP/network server | **Incompatible with Java 17** (`spark:4.0.5-python3` runs Temurin 17) | Requires Java 21 + Spark/Delta/Derby integration or supported Derby-free catalog | Trivy 0.77.0 confirms retained | **Upstream blocker** |
| `CVE-2026-6653` | `libxml2` (Debian 12 Bookworm) | `2.9.14+dfsg-1.3~deb12u6` | Debian Forky/Sid `2.15.4+dfsg-1` (Bookworm postponed) | Confirmed applicable (benign SQL XML probe succeeded under CDC role) | Preserving Bookworm PostgreSQL 16 collation/ABI contract | Require signed Bookworm backport or separately qualified PG 16 base with verified collation/slot migration | Trivy 0.77.0 confirms retained | **Upstream blocker** |
| `CVE-2025-7458` | `libsqlite3-0` (Debian 12 Bookworm) | `3.40.1-2+deb12u2` | Debian Trixie `3.46.1-7+deb13u2` (Bookworm `<no-dsa>`) | Spark Python loads system SQLite; untrusted SQL unverified | Required by Python stdlib/GnuPG in Bookworm | Require signed Bookworm fix or coherent Trixie/supported base | Trivy 0.77.0 confirms retained | **Upstream blocker** |
| `CVE-2023-45853` | `zlib1g` (Debian 12 Bookworm, MiniZip) | `1:1.2.13.dfsg-1` | Trixie `1:1.3.dfsg+really1.3.1-1` | **Proven non-applicable** (Debian excludes MiniZip from Bookworm `libz.so.1`) | Exact binary SHA-256 unchanged | Retain raw scanner row + bounded non-applicability evidence | Trivy 0.77.0 + retained binary proof | **Proven non-applicable** |
| Lifecycle (EOL) | `python:3.10-slim-bookworm` (`3.10.22`, Expat `2.8.5`) | `3.10.22` | Python `3.12+` (supported) | Active Spark/GX runtime; 3.10 reached EOL | Requires rebuilt `spark-gx.lock` native wheels + GX/PySpark/Delta qualification | Plan separate Cycle 02 Python 3.12+ + GX lock qualification (cannot be mixed with OS-only changes without full wheel hash lock) | Verified in `Dockerfile` | **Unresolved (planned Cycle 02)** |

---

## 5. Service-Specific Images Evaluation

The four `stokora-local` services (`stokora-postgres`, `stokora-kafka`, `stokora-connect`, `stokora-spark`) currently share one combined image (`stokora:local` / `stokora:sec01-cycle01`).

| Architecture Option | Expected C/H Footprint (per role) | Operational & Security Assessment |
|---|---|---|
| **Shared hardened image (`stokora:sec01-cycle01`)** | All 4 containers inherit `4C / 156H` (107 Debian OS HIGH + 49 JVM/Python HIGH) | Simplest single-image build (`service.py` provisions trust/credentials/PKCS12 via `openssl` + `keytool` inside `postgres`), but exposes Spark JVM JARs inside `postgres`/`kafka`/`connect` and Debian Bookworm OS packages inside `kafka`/`connect`. |
| **Kafka-specific image** (historical `41d20c3de57d…`, Alpine Kafka 4.3.2) | **0C / 0H** (retained exact-image scan) | Eliminates all Debian Bookworm, Python, and Spark JARs from the broker container. Must preserve KRaft cluster/node IDs, SASL_SSL, ACLs, and `/var/lib/stokora-kafka` ownership. |
| **Connect-specific image** (historical `b5b540613614…`, Alpine Connect 4.3.2 + Debezium PG 3.7.1) | **0C / 0H** (retained exact-image scan) | Eliminates all Debian Bookworm, Python, and Spark JARs from Connect. Can move `keytool` PKCS12 truststore conversion from `postgres` startup into `connect` startup with atomic writes to `connect_credentials`. |
| **PostgreSQL-specific image** (Bookworm PG 16.16, no Spark/Kafka/Python-GX) | **3C / ~107H** (removes all 49 JVM/Python HIGH + Derby CRITICAL) | Preserves Bookworm collation, WAL, replication slot, and `pg` volume ABI. Still blocked by Bookworm `libxml2` (`CVE-2026-6653`) and `libsqlite3-0` (`CVE-2025-7458`) until Debian backports or a separately qualified PG 16 migration. |
| **Spark-specific image** (Spark 4.0.5 + Cycle 01 JARs + Python 3.12+ GX) | **1C / ~49H** (if on non-Bookworm/updated OS; removes PG/Kafka server binaries) | Isolates Spark/Delta/GX/Python upgrades (including Java 21 + Derby and Python 3.12+ migration) from PostgreSQL collation risk. |

**Cycle 01 Decision:** Do **not** perform an experimental four-Dockerfile migration in Cycle 01. Splitting images provides a **real, measurable security and maintainability benefit** (immediately dropping `kafka` and `connect` to 0C/0H and decoupling Spark's Java 21 / Python 3.12+ upgrades from PostgreSQL's Bookworm collation constraint), so it is recommended as the structured **Cycle 02** milestone once `postgres` bootstrap (`keytool` transfer to `connect`) and the `stokora-local` 4-container contract are formally scoped.

---

## 6. Mandatory Regression & Forecasting Parity Results (`stokora:sec01-cycle01`)

All tests below were executed **fresh on 2026-12-03** against `stokora:sec01-cycle01` (`sha256:3c8649186b6a349ca45e31125e1f3ede14ddf6fc71e9a8f5fb290cd68f106e03`) in isolated containers/Compose project `stokora-sec01-cycle01`, then cleaned up (`down -v`).

| Check | Result | Observed Evidence |
|---|---|---|
| JAR inventory & classpath integrity | **PASS** | 276 Spark JARs; `Hadoop 3.4.3` (relocated Avro `1.11.4`), `BC 1.87`, 18 Netty `4.1.141.Final` modules, 0 legacy `3.4.1`/`1.80`/`4.1.118.Final` JARs, `/opt/spark/examples` and `connect-repl` absent. |
| Spark SQL, Delta write/read/time-travel, MLlib transform (no training) | **PASS** | `Delta counts: v0=2, v1=3`, `Spark SQL sum: 60`, `MLlib VectorAssembler rows: 3`, `BC SHA-256 len: 32`. |
| 18 contract tests (`stokora test`) | **PASS** | `Ran 18 tests in 0.200s — OK` (and `0.223s` standalone). |
| Isolated 4-service startup (`stokora-sec01-cycle01`) | **PASS** | All 4 containers (`postgres`, `kafka`, `connect`, `spark`) reached `(healthy)` with private bridge, read-only root, resource limits. |
| PostgreSQL TLS 1.3 & negative auth/plaintext tests | **PASS** | Plaintext rejected, invalid credential rejected, `pg_stat_ssl` confirmed `TLSv1.3`. |
| Kafka SASL_SSL & observer ACL write denial | **PASS** | Observer write to `stokora.operational.sales_events` denied; authenticated offset query succeeded (`:28`). |
| Connect mTLS negative & positive checks | **PASS** | Request without client cert failed (`SSLError`); request with `operator.crt`/`operator.key` returned `sales` connector + task 0 `RUNNING`. |
| Non-empty Debezium initial snapshot (28 two-tenant rows) | **PASS** | All 28 `op=r` rows accepted (offsets 0–27, including `snapshot="first"`), exact `SIM_A`/`SIM_B` keys, quantities, and LSNs; negative `snapshot=1` and `op=c,snapshot=first` rejected. |
| Competing writer, pre-commit crash (72), post-commit crash (73) | **PASS** | Competing writer denied with no checkpoint; `RC_BEFORE=72` left v0 + no ack; `RC_AFTER=73` retried idempotently (`committed=false`). |
| CRUD (INSERT/UPDATE/DELETE), tombstone, quarantine, replay | **PASS** | 34 receipts, 32 unique mutations, monotonic LSN, broker binding mismatch rejected, offset 33 quarantined (`invalid_key`), fresh replay preserved exact Delta log SHA-256 (peak `1,190,653,952` B). |
| Gold reconciliation `6 → 4 → 6`, tenant isolation, GX, overlap, CDC→forecast | **PASS** | Calendar `6 → 4 → 6`, 11/11 GX expectations, cross-tenant `SIM_A → SIM_B` denied, overlap + expiry fail closed, CDC→forecast 21 issued / 6 scored / errors 27, 34, 37 / actual 153. |
| Expired-offset retention rejection (`gap`) | **PASS** | Stale checkpoint at offset 28 below broker low watermark 33 failed closed (`OffsetOutOfRangeException`); Delta logs unchanged (peak `1,661,050,880` B). |
| Frozen STEP 07 forecasting parity (all 4 reference SHA-256) | **PASS** | `run_id=ce12a62df218b8f6429efe47d094df8b9b15315beafa8f175658d9f96a0e6372`, 783 origins, 16,443 forecast rows, 800 scored/method; Naive `0.86125 / 21.2327%`, Seasonal Naive `0.03000 / 0.7396%`, Moving Average `0.73806 / 18.1955%`; all 4 SHA-256 hashes matched (`features`, `forecasts`, `labels`, `coverage`); peak `1,241,292,800` B. |
| `test_leakage.py` & `test_pre_step08.py` | **PASS** | All temporal leakage, future perturbation, revision-clock, category oracle, and coverage assertions passed. |
| 74 protected historical hashes (before & after) | **PASS** | 32/32 Bronze (`stokora-processing_bronze_data`) + 42/42 Stream (`stokora-streaming_stream_data`) matched before and after all tests. |
| Gitleaks v8.30.1 (`dir` on worktree) | **PASS** | `no leaks found` (exit 0). |

---

## 7. Remaining Blockers & Next Implementation Task

1. **SEC-01 verdict:** **PARTIAL** (Supply-chain assurance **FAIL** — 4 CRITICAL [3 upstream blockers + 1 proven non-applicable] and 156 HIGH occurrences remain).
2. **STEP 08 eligibility:** **BLOCKED** (including synthetic mode).
3. **Next implementation task (Cycle 02):**
   - Split the shared image into role-specific images inside the canonical 4-container `stokora-local` Compose stack (adopting the 0C/0H Alpine Kafka 4.3.2 and Debezium Connect 3.7.1 builds, moving `keytool` truststore creation into Connect startup, and separating Spark from PostgreSQL Bookworm).
   - Upgrade Spark's Python runtime from EOL `3.10.22` to a supported `3.12+` release with regenerated hash-pinned `spark-gx.lock` wheels, and track Java 21 + Derby `10.17.1.0` / Debian Bookworm `libxml2` & `libsqlite3-0` fixes.
