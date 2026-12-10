# AGENTS.md

## A. Project identity

STOKORA is an academic retail demand forecasting prototype. It reconciles batch sales and operational changes, then forecasts daily demand by tenant, store and product. The supported profile is local, CPU-only and synthetic. The implemented pipeline ends at statistical baselines. MLlib training, MLflow experiments, purchase decisions, approvals, public application APIs, dashboards and production operations are future work.

Continue development through STEP 12 under the project owner's supervision. There is no developer handover. The current owner-designated implementation agent is **Gemini 4** (resuming and completing SEC-01 Cycle 05 onward). Historical implementation record: Claude Opus led SEC-01 Cycles 02–04 and initiated Cycle 05; earlier Codex and Gemini Cycle 01 work is preserved as reviewed history. Resolve SEC-01 before STEP 08.

## B. Architecture

The fixture generator writes PostgreSQL sales. Debezium reads the logical slot and publishes Kafka records. Spark Structured Streaming binds the broker and topic identities, records durable receipts and merges unique mutations into Delta Bronze. Separately, the CSV importer atomically records batch rows, load markers and quarantine. Silver reconciles accepted data and tenant scope. Gold materializes validated daily aggregates and quality outcomes. Feature engineering and baselines consume approved Gold snapshots with chronological partitions. Read the [architecture contract](docs/architecture-contract.md), [CDC design](docs/cdc-streaming.md), [Lambda design](docs/lambda.md) and [feature dictionary](docs/ml/feature_dictionary.md).

## C. Docker invariant

The normal Compose project is **stokora-local** and has exactly four containers.

| Compose service | Container | Duty and storage | Limit |
|---|---|---|---|
| postgres | stokora-postgres | Operational rows, WAL and replication slot. Provisions scoped credential volumes. | 1 CPU, 768 MiB |
| kafka | stokora-kafka | KRaft log, cluster metadata, topics and offsets in the kafka volume. | 1 CPU, 1024 MiB |
| connect | stokora-connect | Debezium worker. Connector config and offsets reside in Kafka. | 1 CPU, 1024 MiB |
| spark | stokora-spark | On-demand CDC, batch, quality, Gold and forecasts. Named stream, batch, gold and forecast volumes. | 2 CPU, 3328 MiB |

Health dependencies order startup PostgreSQL, Kafka, Connect, Spark. Traffic stays on the internal Compose bridge. PostgreSQL uses TLS and SCRAM, Kafka uses SASL_SSL and ACLs, and the Connect management endpoint requires a client certificate. Credential mounts are scoped by role and share a trust root. Images use read-only root filesystems. A healthy unchanged Compose project is reused. Use the existing Spark container for regular jobs. A temporary qualification environment needs isolated names, fresh synthetic storage, resource bounds and an explicit cleanup scope.

## D. Development environment

Use Docker Desktop or Docker Engine with Linux amd64 containers, modern Compose v2, Git and PowerShell 7. Allocate at least 8 GiB to the engine. Offline Spark jobs require kernel Landlock network ABI 4 or later. Host Python, Java, Kafka, PostgreSQL and a GPU are unnecessary. From the repository root:

~~~powershell
./scripts/stokora.ps1 build
./scripts/stokora.ps1 up
./scripts/stokora.ps1 status
./scripts/stokora.ps1 test
./scripts/stokora.ps1 generate
./scripts/stokora.ps1 pipeline
./scripts/stokora.ps1 forecast
./scripts/stokora.ps1 logs
./scripts/stokora.ps1 stop
~~~

Build on first setup or after an approved dependency change. Read the [handover](docs/HANDOVER.md) and [lifecycle guide](reports/infrastructure/DOCKER_LIFECYCLE_GUIDE.md) before recovery, changes to dependencies or restarting existing state.

## E. Repository navigation

- infra/compose/local.yml defines four role-specific build targets in infra/docker/Dockerfile. service.py dispatches services and synthetic jobs. The Cycle 02 images require approval before adoption in the existing stack. Other Compose profiles are historical or specialized.
- scripts/stokora.ps1 wraps the canonical commands. scripts/verify_local_compose.ps1 deliberately stops and starts the stack to verify lifecycle and persistence.
- pipelines/generators, adapters, batch, streaming, storage, silver, gold, quality, features and ml contain the processing stages in dependency order.
- contracts/ holds the event contracts. tests/data has the 18 contract tests and explicitly synthetic CSVs. tests/integration and tests/ml hold storage, CDC and forecasting checks.
- docs/ contains decisions, contracts and the handover. reports/ records engineering decisions. Original acceptance evidence may be private and unavailable in a clone.
- data/ tracks documentation and safe manifests only. Runtime and restricted datasets remain local.

## F. Agent workflow

Read this file and the relevant design and issue documents. Inspect Git status and scope the task. Plan the smallest change that preserves established contracts, reuse existing entry points, then run targeted and relevant integration tests. Check security and data integrity, update documentation, record observed results and stop at approval boundaries. Keep historical evidence immutable.

Apply the [performance, scalability, reliability and resilience standard](docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md) to every change and record measured results in the [acceptance matrix](docs/standards/PERFORMANCE_ACCEPTANCE_MATRIX.md). Functional, security, measured-performance and reliability gates are separate. Never invent targets or measurements, compare like for like, and report percentiles only when the sample size supports them. Add no Redis, Kubernetes, extra database or service without a measured need.

**Future frontend milestone (not authorized yet).** When the owner authorizes frontend work:
- Follow the five owner-provided inventory and SaaS dashboard design references, and preserve the approved STOKORA logo and brand.
- Build a premium, minimalist, responsive interface. Avoid generic, overcrowded dashboards and decorative fake KPIs.
- Prepare desktop and mobile previews for owner approval before building.
- Integrate GSAP for purposeful animation, transitions and micro-interactions. Honour `prefers-reduced-motion` with an accessible reduced or static alternative.
- Prevent layout thrashing, excessive re-rendering and animation jank: animate `transform` and `opacity`, batch DOM reads and writes, and clean up timelines.
- Measure Core Web Vitals (LCP, INP, CLS) and interaction performance on desktop and mobile profiles.
- Do not build the frontend during a security cycle.

## G. Git policy

Use scoped agent branches (`gemini/` for new Gemini 4 milestones, keeping `claude/sec01-cycle05` for Cycle 05 continuity and preserving earlier `codex/`, `gemini/`, and `claude/` branches intact) unless the owner says otherwise. Keep commits focused on a reviewable milestone. Preserve other contributors’ changes and published ancestry. Preparation, local commits, merges and publication are distinct actions. Obtain authorization before committing or publishing. Avoid force-push, resets, unauthorized merges, remote changes and historical re-dating. Exclude credentials, private keys, environment files, real datasets, volumes, checkpoints, databases and private test evidence.

## H. Security policy

Retain TLS, SASL_SSL and scoped ACLs. Keep service ports private, validate input, enforce tenant constraints and preserve least privilege. Use Gitleaks for source and applicable history. Inventory and scan exact runtime digests and preserve SBOM evidence. The active deployed image (`stokora:local`, `sha256:b135920112d909624c3a4370213afa1c68ba6351ef4a347196ba641f4c638e93`) carries 11 critical and 225 high retained scanner occurrences. The isolated Cycle 01 candidate (`stokora:sec01-cycle01`, `sha256:3c8649186b6a349ca45e31125e1f3ede14ddf6fc71e9a8f5fb290cd68f106e03`, CycloneDX SBOM `sha256:a5710b2dd07f66ce8fde4c43a7951a5f95fbb0edbed425a897f11c8d890039f2`) upgrades Hadoop `3.4.3` (Avro `1.11.4`), Bouncy Castle `bcprov-jdk18on 1.87`, Netty `4.1.141.Final` (21 aligned JARs), omits unused `/opt/spark/examples` and `/opt/spark/jars/connect-repl`, retains Gosu removal, and scans at **4 critical and 156 high** (Trivy 0.77.0, DB 2026-12-03, 0 new CVEs). Remaining critical blockers are Derby `10.16.1.1` (Java 17 vs Java 21), Debian Bookworm `libxml2` (`CVE-2026-6653`), `libsqlite3-0` (`CVE-2025-7458`), and bounded non-applicable Bookworm `zlib1g` (`CVE-2023-45853`), plus Python 3.10 EOL and 156 high occurrences. SEC-01 remains **PARTIAL**, supply-chain threshold **FAIL**, and STEP 08 **BLOCKED**. See [SEC-01 Cycle 01 audit](reports/audits/SEC_01_CYCLE_01.md). Treat a fix as verified only after supported update, scan and relevant regression (18 contracts, 4-service TLS/SASL_SSL/mTLS/ACL, 28-row non-empty snapshot, pre/post-commit crashes, replay, retention denial, Gold `6 → 4 → 6`, frozen 4-hash parity, and 74 protected hashes). Waivers, scanner suppression, image promotion and production deployment require formal policy and owner decisions. An agent may never grant an exception on its own.

Cycle 02 splits the runtime into four role images in one Compose project: PostgreSQL 16.16 on Debian Trixie (r6), Kafka 4.3.2 and Connect/Debezium 3.7.1 (r3), and Spark 4.0.5 on CPython 3.13.18 Trixie with the in-memory catalog (r6). Derby, the Hive/Thrift/ZooKeeper/JLine stack, pip and GnuPG are absent from the runtimes. Under the 2026-12-07 Trivy 0.77.0 database the stack has **1 critical and 130 high** occurrences across **34 distinct IDs** (PostgreSQL 1/58, Kafka 0/0, Connect 0/0, Spark 0/72); the single Cycle 01 image scans 4/147 with 66 distinct IDs under the same database. The remaining critical is Debian libxml2 `CVE-2026-6653` (linked by `postgres`, no Debian fix). The remaining highs have no vendor fix or are shaded inside Hadoop, Parquet and Spark JARs ([per-finding inventory](reports/audits/SEC_01_CYCLE_02_FINDINGS.csv)). An existing Bookworm PostgreSQL cluster must follow the [collation migration runbook](docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md). The canonical containers stay stopped on the older shared image; adoption, the legacy-CA rotation and any image promotion are owner decisions. Image builds must fail closed: every Debian and Alpine package stage runs through `infra/docker/apt-fail-closed.sh` or `apk-fail-closed.sh` (no insecure apt/apk configuration, CA bundle required for HTTPS sources, any index or signature failure fails the build, no update left unapplied). A scan is qualification evidence only when `scripts/security/verify_scan.py` returns PASS for it ([scanner integrity](docs/security/SCANNER_INTEGRITY.md)); never filter or suppress findings to obtain PASS. Credentials created before Cycle 02 need the [TLS CA rotation](docs/runbooks/TLS_CA_ROTATION.md) before Cycle 02+ images run on them; canonical rotation is an owner decision. Performance claims follow the trial-level protocol of the [Cycle 03 baseline](reports/performance/SEC_01_CYCLE_03_BASELINE.md): samples that share a timer phase or a JVM start are not independent. Cycle 03 moves the Kafka broker to the Temurin 17 JRE (PERF-02: JDK 21 slowed its provisioning CLI JVMs); Connect stays on JDK 21. The Cycle 03 candidate set scans identically (1 critical, 130 high, 34 distinct) and passes the full suite with unchanged frozen parity; it is not adopted. See the [Cycle 02 audit](reports/audits/SEC_01_CYCLE_02.md) and the [Cycle 03 audit](reports/audits/SEC_01_CYCLE_03.md).

Cycle 04 qualified a PostgreSQL candidate on Red Hat UBI 10 minimal with PGDG PostgreSQL 16.16 (`postgres-ubi-runtime`, glibc 2.39, libxml2 2.12.5; `stokora-postgres:sec01-cycle04-u2`) and a Spark candidate without the unused `spark-connect` JAR (`stokora-spark:sec01-cycle04-s1`). With Kafka and Connect c1 unchanged, the candidate set scans **0 critical and 71 high** (27 distinct, all in Spark: 47 Debian Trixie occurrences without fixes and 24 shaded in Hadoop, Parquet and Spark JARs). Alpine was rejected for the existing cluster (musl collation is unversioned and bytewise; its Gosu Go binary adds a critical). UBI package stages run through `infra/docker/dnf-fail-closed.sh` (pinned PGDG key, `gpgcheck`/`repo_gpgcheck`, HTTPS only). Integrity PASS of a scan is not vulnerability acceptance. Neither candidate is adopted: `infra/compose/local.yml` still builds the Debian targets, and moving an existing cluster to UBI follows the UBI section of the [collation migration runbook](docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md) (glibc 2.36 → 2.39, binaries under `/usr/pgsql-16/bin`, no `tar` in the image). Business questions A01, A02, P01, P02 and D01 are recorded verbatim in [business requirements](docs/requirements/BUSINESS_REQUIREMENTS.md) and traced in the [traceability matrix](docs/requirements/BUSINESS_TRACEABILITY_MATRIX.md); do not equate selling price with acquisition cost and do not invent supplier or inventory observations. See the [Cycle 04 audit](reports/audits/SEC_01_CYCLE_04.md).

Cycle 05 qualified the Spark UBI 10 runtime (`spark-ubi-runtime`, distro CPython 3.12.16, Red Hat OpenJDK 21.0.13.1, `spark-gx-py312.lock`), added RPM vendor coverage verification (29/29 verifier tests; 4 PGDG 16.16 RPMs manually reviewed with 0 open advisories), qualified `scheduled.rebalance.max.delay.ms=10000` across a 14-scenario resilience matrix (cutting 60 s partition task restart from `308.0/307.6 s` to `17.7/18.0 s` with 0 missing/unexpected rows), and verified CDC health classifier v2 (`scripts/ops/cdc_health.py`, 15/15 unit tests + 10-minute idle-after-burst 58/58 `HEALTHY_IDLE` and 150 s real-stall negative control). Under the 2026-12-07 Trivy 0.77.0 database, the final `f1` candidate set (`stokora-postgres:sec01-cycle05-f1` `sha256:25ab9d9a…`, `stokora-kafka:sec01-cycle05-f1` `sha256:7c92d732…`, `stokora-connect:sec01-cycle05-f1` `sha256:47528011…`, `stokora-spark:sec01-cycle05-f1` `sha256:55f18102…`) passes 4/4 scanner integrity checks and scans **0 critical and 24 high** across **16 distinct CVE IDs** (0 OS high across all 4 images; all 24 high are upstream-blocked in bundled Hadoop/Parquet/Spark JARs). The full 15-phase functional suite, 20,000-row backlog drain (60.4 s, 331.1 rows/s, peak 348/512 PIDs, 339 JVM threads), frozen STEP 07 4-hash parity, and 74/74 protected historical hashes all passed. **SEC-01 remains PARTIAL, supply-chain assurance FAIL, runtime adoption BLOCKED on owner, and STEP 08 BLOCKED.** See the [Cycle 05 audit](reports/audits/SEC_01_CYCLE_05.md) and [Cycle 05 baseline](reports/performance/SEC_01_CYCLE_05_BASELINE.md).

SCALE-01 (committed locally on `gemini/scale01` at `eb59ff7`) replaced the driver-side 10,000-row Gold collection cliff (`take(10001)`) and driver-side pandas GX validation with distributed Spark SQL Silver/Gold processing (`pipelines/silver/distributed.py`), distributed Spark SQL 11-expectation validation (`pipelines/quality/silver.py`), explicit distributed workload bound (`STOKORA_GOLD_MAX_SOURCE_ROWS=1_000_000`), adaptive output coalescing (`2..8` files), and the three Spark SQL thread-pool caps of 16 in `pipelines/storage/bronze.py`.

SCALE-02 (committed locally on `gemini/scale02` at `3d5d30c`) added incremental CDC change detection and affected-key/affected-series Silver/Gold recomputation (`pipelines/gold/incremental.py`, `pipelines/gold/publish.py`) with explicit auditable `full_rebuild` fallback, hardened `gold_view` manifest barrier, and non-destructive Delta SQL `OPTIMIZE` compaction (`pipelines/storage/maintenance.py`, [maintenance runbook](docs/runbooks/DELTA_STORAGE_MAINTENANCE.md)). Candidate `stokora-spark:scale02-s1` (`sha256:90ef152d…`) achieves bit-for-bit oracle parity across all 12 marts (`2.15×` faster at 500k Bronze rows / `0.1%` delta, `20 → 1` active files on `1.96M` rows in `10.31 s`, peak `2,308.6 MiB`), passes offline Trivy 0.77.0 scanner integrity at unchanged **0 critical / 24 high / 16 distinct** (0 new CVEs, 552 SBOM components), passes all 15 isolated regression phases, exact 4-hash STEP 07 parity, 20,000-row backlog drain (`67.4 s`, `296.7 rows/s`, 0 missing/dup), 74/74 protected hashes, and Gitleaks (`0` leaks).

Pre-STEP 08 final qualification (committed locally on `gemini/pre-step08-final` at `93d95c7`) verified 20k CDC thread/PID bounds (`346/512` PIDs, `337` JVM threads, `16/16/16` SQL pool caps), confirmed no supported upstream Spark 4.0.x/Hadoop 3.4.x/Parquet 1.15.x patch clears the 16 remaining HIGH CVEs, and established [business KPI data contracts](contracts/business_kpis.md) (A01–D01), [synthetic dataset specification](docs/data/SYNTHETIC_DATASET_SPEC.md) (`sim-spec-v1`), and automated contract tests (`tests/data/test_business_contracts.py`, `3/3 PASS`).

DATA-01 (committed locally on `gemini/data01` at `e48d5d6`) implemented the deterministic synthetic retail business dataset generator (`pipelines/generators/business_dataset.py`, `sim-spec-v1.0`, 4 profiles including 730-day `business_demo` and 1,096-day 3-cycle `seasonal_ml`), batch Delta Bronze ingestion with quarantine & idempotency (`pipelines/batch/import_business_sim.py`), [data dictionary](docs/data/DATA_01_DICTIONARY.md), and automated quality/conservation/leakage/A01–D01 oracle tests.

BUSINESS-01 (committed locally on `gemini/business01` at `fc12ede`) implemented Silver business integration (`pipelines/silver/business.py`), 6 authorized Gold analytical KPI marts for A01 and A02 (`pipelines/gold/business_marts.py`, [KPI dictionary](docs/data/BUSINESS_KPI_DICTIONARY.md)), attempt-scoped atomic manifest publication, authorized `business_view` reader, incremental fact-append recomputation with automatic `full_rebuild` fallback on dimension/calendar changes, and independent KPI oracle & isolation tests (`tests/integration/lambda/test_business01_marts.py`).

API-01 (committed locally on `gemini/api01` at `fcd3d21`) hardened publication-attempt identity with unique `publish_attempt_id` (`uuid4().hex`) in `pipelines/gold/business_marts.py` and implemented the secure, versioned FastAPI analytical backend (`services/api/`: 11 endpoints, HS256 JWT + RBAC/ABAC + `_delta_log`-versioned manifest cache + scope-aware LRU cache, `stokora-api:api01-s1` `sha256:7be3ac8e…`).

UI-01 (committed locally on `gemini/ui01` at `342dff4`) implemented the first STOKORA user-facing Next.js `16.5.1` + TypeScript `5.9.3` + GSAP `3.15.1` Business Intelligence application (`services/web/`) for A01 and A02 using the approved STOKORA logo (`07_REFERENCES/branding/stokora-logo-transparent-fidele.png`) and official brand tokens (`stokora-design-tokens.css`), server-side `HttpOnly` HS256 BFF auth & allowlisted API proxy, and isolated Compose qualification (`infra/compose/ui-qualify.yml`; `stokora-web:ui01-s1` `sha256:4a43e229…`, `0 CRITICAL / 0 HIGH / 0 MEDIUM / 0 LOW`).

DECISION-01 (committed locally on `gemini/decision01` at `68b0a12`) implemented the standalone mathematical replenishment optimization engine (`services/decision/`: `models.py`, `solver.py`, `fixtures.py`, [DECISION_MODEL.md](docs/optimization/DECISION_MODEL.md)) for **D01** using the already hash-locked `scipy==1.15.3` HiGHS MILP solver (`0` new dependencies, `0` new CVEs), exact integer minor-unit monetary arithmetic, MLlib-independent `ForecastInputRecord` boundary, MOQ/multiple/lead-time/anti-overstock constraints, mandatory `approval_status = "pending_human_approval"`, and `24/24` exhaustive brute-force oracles, negative controls, DATA-01 scenarios (`2.07–2.42 ms` `OPTIMAL`), and scale benchmarks (`N=30` `22 ms`, `N=80` `63.7 ms`, `N=200` `114.9 ms` `OPTIMAL`; `N=500` `TIME_LIMIT` at `0.0078%` gap). See [DECISION-01 acceptance](reports/audits/DECISION_01_ACCEPTANCE.md) and [DECISION-01 baseline](reports/performance/DECISION_01_BASELINE.md).

STEP 08 (committed locally on `gemini/step08` at `b1d0f5d`) proceeds under **explicit owner authorization separating isolated synthetic development eligibility from canonical deployment and production release eligibility**. Candidate image `stokora-spark:step08-s1` (`sha256:d4f5d2c3…`, `mlflow-skinny==3.18.0` + 20 SHA-256 hash-locked wheels, `0` new CVEs) implemented `pipelines/ml/step08/` (`10/10` E2E PASS).

STEP 09 (committed locally on `gemini/step09` at `eefc1c7`) integrated predictive serving, time-aware HiGHS MILP optimization (`d01-milp-v1.1-timephased`), secure FastAPI endpoints (`23` OpenAPI paths), and transactional PostgreSQL `16.16` UBI approval & append-only audit persistence (`9/9` STEP 09A/09B + `15/15` STEP 09E live PASS).

STEP 10 (branch `gemini/step10`, uncommitted, branched from `eefc1c7`) completes the French-language Next.js `16.5.1` + TypeScript + GSAP `3.15.1` + Recharts application (`services/web/`, `stokora-web:step10-s1` `sha256:8332ebbb…`, `0 CRITICAL / 0 HIGH / 0 MEDIUM / 0 LOW`, `39` SBOM components, `1.5 MB` static chunks, `0` new npm dependencies) exposing all five approved objectives (A01, A02, P01, P02, D01) through a double-submit CSRF-hardened server-side BFF (`23` allowlisted routes), live 3-service qualification stack (`infra/compose/step10-qualify.yml`), and real Google Chrome CDP E2E acceptance (`LCP=244 ms`, `CLS=0.0213`, `DCL=26 ms`, `0` broken images, `0` console/page errors, `0 px` overflow across `360/390/768/1024/1440/1920 px`, `12` runtime PNG screenshots). Visual conformity against the 5 external references & owner visual approval remain `NOT VERIFIED`. **Governance invariants unchanged:** `SEC-01: PARTIAL`, `Supply-chain assurance: FAIL`, `Canonical deployment eligibility: BLOCKED`, `Production release eligibility: BLOCKED`. See [STEP 10 acceptance](reports/audits/STEP_10_ACCEPTANCE.md), [STEP 10 baseline](reports/performance/STEP_10_BASELINE.md), and [VISUAL_ACCEPTANCE.md](docs/frontend/VISUAL_ACCEPTANCE.md).

## I. Data governance

Synthetic data is the default. Real M5 is blocked until authorized acquisition and permitted-use evidence are documented. Preserve source identities, bytes, checkpoints and Delta versions. Wall-clock defaults or business dates cannot reconstruct what a forecast origin could know. Keep business date, arrival and genuinely observed availability distinct. Preserve tenant keys throughout joins. Test chronological splits, future-data rejection, visible revisions and replay on disposable data. Read the [handover issue register](reports/audits/PRE_STEP_08_ISSUE_REGISTER.md).

## J. Tests and acceptance

Run test, generate, pipeline and forecast as shown above. Run ./scripts/stokora.ps1 recover for post-commit crash and replay. The fixture expects 18 passing contract tests, eight Kafka receipts, seven mutations, one tombstone and Gold 6 → 4 → 6. Recheck tenant isolation, ACL denial, TLS, quarantine, approved storage and health after relevant changes. Run scripts/verify_local_compose.ps1 only during an authorized restart window. Use the [handover checklist](docs/HANDOVER_CHECKLIST.md) and [readiness report](reports/audits/STOKORA_HANDOVER_READINESS.md).

Frozen STEP 07 has 783 origins, 16,443 forecast rows and 800 scored rows per method. Naive MAE/WAPE 0.8613/21.23%, seasonal naive 0.0300/0.74%, moving average 0.7381/18.20%. Full parity requires all four reference checksums and matching scored keys. The private frozen Gold baseline may be unavailable to a new clone. Record whether evidence is fresh or retained. PASS means observed acceptance evidence, FAIL means a check ran and missed criteria, BLOCKED means a dependency prevents verification, and NOT RUN means no execution was performed. Accept only the scope actually demonstrated.

## K. Milestones

| Step | Scope | State |
|---|---|---|
| 01 | Architecture and repository baseline | PASS in the original synthetic functional scope |
| 02 | Contracts, provenance and synthetic generator | PASS in the original synthetic functional scope |
| 03 | Operational database and secured CDC fixture | PASS in the original synthetic functional scope |
| 04 | Spark batch and Delta Bronze | PASS in the original synthetic functional scope |
| 05 | Streaming Bronze, identity, crash and replay | PASS in the original synthetic functional scope |
| 06 | Silver, Gold, quality and Lambda reconciliation | PASS in the original synthetic functional scope |
| 07 | Temporal features and forecast baselines | PASS in the original synthetic functional scope |
| 08 | MLlib and MLflow | **PASS in owner-authorized isolated synthetic development** (`gemini/step08`); canonical deployment & production release **BLOCKED** |
| 09 | Decision and atomic approvals | **PASS in owner-authorized isolated synthetic development** (`gemini/step09`); canonical deployment & production release **BLOCKED** |
| 10 | Application, API and access control | **PASS in owner-authorized isolated synthetic development** (`gemini/step10`); visual conformity `NOT VERIFIED`; canonical & production **BLOCKED** |
| 11 | Orchestration, BI and observability | Not started |
| 12 | Final controls, end-to-end audit and delivery | Not started |

## L. Prohibited operations

Preserve protected Docker volumes, Kafka identity, databases, Delta snapshots and original evidence. Avoid destructive actions, unauthorized real data, history rewrites, unapproved deployment and changes that bypass gates. Stop before STEP 08 until both the security gate and explicit owner approval are present. Do not claim tests, recovery or security results without evidence.

## M. Completion reporting

Report the objective, changes, files, tests and observed outcomes, security impact, remaining blockers, Git status and exact next action. State any skipped verification and material assumptions.

## Independent certification boundary

See the [STEP 01–07 certification](reports/audits/STOKORA_STEPS_01_07_CERTIFICATION.md) before extending the prototype. The documented forecast job reads the frozen-policy batch-derived Gold slice and an additional synthetic forecast fixture. A separate certification test exercised PostgreSQL-derived Gold through the same feature and baseline functions. Its operational test data does not change the approved baseline contract. Read the [STEP 08 entry contract](docs/STEP_08_ENTRY_CONTRACT.md) for prerequisites. The step remains unauthorized.


## Final functional gate

STEP 01–07 each passed the original synthetic functional scope. The fresh isolated full pipeline passed, including a non-empty Debezium snapshot, pre/post-commit crash recovery, expired-offset denial, Gold corrections and repeatable forecasts. See the [final gate evidence](reports/audits/STOKORA_7_OF_7_FINAL_GATE.md). The active runtime remains on the published image. Review and restricted synthetic development remain in scope. Artifact publication, runtime adoption and STEP 08 require their own owner authorization. SEC-01 remains PARTIAL, supply-chain assurance FAILS and STEP 08 is BLOCKED. Real M5, genuine historical availability, independent restore and host encryption remain separately governed.

## I. Real data (V2, 2026-12-09)

FreshRetailNet-LT (Dingdong Inc., CC BY 4.0, Hugging Face revision `dcf724623c45d4b0029521297618eff1a95668ec`) replaces M5 as the primary real historical source. M5 is **ARCHIVED / RIGHTS_BLOCKED / NOT SELECTABLE**: keep its files, manifests, importers, `require_real_m5_clearance()` and evidence unchanged. RTS Mendeley is `DOWNLOAD_BLOCKED`; do not retry blocked automated downloads. Local data lives under `data/external/` (Git-ignored); the isolated host environment is `tools/real_data` (uv, hash-locked). FreshRetailNet-LT sales are publisher-normalized (`normalized_sales_index`): never present them as physical units, money, purchasing quantities or inventory; `hours_stock_status` 1 = out of stock, `stock_hour6_22_cnt` counts hours 6–21. Real-data Spark/MLlib/CDC processing is **SECURITY_BLOCKED** until an owner security decision (`RD2-SEC-01`); never lift `require_real_data_runtime_clearance()` without it. Selection of a source is derived from gates in `contracts/datasets/registry.json`. Read `docs/data/REAL_DATASET_STRATEGY.md` and `reports/audits/REAL_DATA_INTEGRATION_ACCEPTANCE.md` first.
