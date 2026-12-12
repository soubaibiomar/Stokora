# Cahier des charges continuation

**Overall verdict PARTIAL.** The released v1.0.0 evidence retains its original scope. Full compliance and release qualification remain open.

## Recovery and scope

Recovered the interrupted `compliance/cdc-full` worktree at `e9e2f701ab024b336daa20262014e95d4636c89d`
(tree `4675f074e9e21d6b6c0c58146dcaf817b84f1a01`). The original patch and selected untracked sources
are under the local temp directory `stokora-compliance-preflight-20261211-211714`. The private comprehension
guide remains untracked. The working tree is dirty and the index is empty. No new commit or push was made.

The corrected reference copies are tracked in the initial [C01 audit](C01_TRACEABILITY_MATRIX.md). The
EMSI teaching support cited in the specification was unavailable. The real evaluation split and accepted model
were outside the execution scope. No released service, checkpoint or accepted data store was restarted or replaced.

## Functional requirements

| ID | Implementation | Runtime verification | Code and outstanding work |
|---|---|---|---|
| F01 Historical data centralization | PARTIAL | Retained real reference Bronze and separate simulation evidence | `pipelines/batch/import_freshretailnet.py`, `import_business_sim.py`. Field-level provenance catalogue and new multisource qualification remain open. FreshRetailNet sales are normalized; operational stock, costs and supplier inputs are simulated. |
| F02 Transactional CDC | Implemented in release | NOT TESTED in this continuation | `pipelines/streaming/consume_cdc.py`. Retained STEP 03/05 evidence. Repeat actual PostgreSQL INSERT/UPDATE/DELETE through the complete Gold path. |
| F03 Bronze and audit provenance | Implemented in release | NOT TESTED in this continuation | `pipelines/batch/frn_real.py`, `pipelines/storage/bronze.py`. Retained STEP 04/06 evidence. Confirm Bronze sources and timestamps in R01. |
| F04 Data quality | PARTIAL | PASS on generated Spark/GX rejection and recovery fixture | `pipelines/quality/freshretailnet.py` gates accepted Silver using Spark checks and a bounded one-row GX validation input. It writes a per-run JSON report before Delta publication. Real workload, representative resource usage and orchestration integration remain open. |
| F05 Consolidated stock and sales | Implemented in release | NOT TESTED in this continuation | `pipelines/gold/business_marts.py`, `pipelines/batch/import_freshretailnet.py`. Retained zero-difference reconciliation. Refresh R01/R02 evidence and verify Spark SQL cube requirement. |
| F06 Forecast and baseline comparison | Implemented in release | Retained v1.0.0 MLlib/MLflow evidence | `pipelines/ml/frn_*`, archived MLflow run `16a7342b…`. Verify retained run artifacts and locked split hashes in the final gate within authorized file scope. |
| F07 Explained alerts | PARTIAL | PASS on generated Spark alert fixture | `services/api/compliance_kpis.py`, `compliance_routes.py`, web risk page. Priority, explanation, missing-date warning and coverage availability tested. Full API/browser scope and workload tests remain open. |
| F08 Recommendation quantity and date | PARTIAL | PASS on eight formula/timing tests | `services/decision/{adapter,models,solver}.py`, web replenishment page. Reservations, position, 35-unit reference, order dates and warnings surfaced. Full UI workflow and data-quality evidence remain open. |
| F09 Human decision workflow | PARTIAL | Retained 23 live and 50 API passes. Four unit passes in this continuation | `infra/sql/compliance_01_decision_modification.sql`, `services/decision/modification.py`, store/routes, web decisions page. New UI submits quantity changes, reason, digest and row version. Requalify live deployment, browser and concurrent modification after source changes. |
| F10 Dashboard KPIs | PARTIAL | PASS on generated stockout episode fixture; scoped decision count exercised in PostgreSQL | `services/api/compliance_kpis.py`, `decision_store.py`, web risk and decisions pages. Reconcile metrics against a representative dataset; verify browser rendering and scoped totals. |
| F11 Airflow | BLOCKED | No qualified scheduler or end-to-end execution | `infra/airflow/dags/stokora_dags.py` still has verification-only stages and stale ingestion/reporting call sites. Exact candidate scan fails threshold. Real DAG execution, retries, MLflow integration and recovery remain outstanding. |
| F12 Monitoring | BLOCKED | Isolated Prometheus configuration and self-scrape PASS | `infra/prometheus/`, `infra/grafana/`. Grafana remains above threshold. Instrumentation across core components, integrated monitoring and outage drill remain open. |
| F13 CSV | PARTIAL | PASS for quoting, formula protection, scoped rejection, selected product and line cap | `services/api/compliance_routes.py`, `decision_store.py` and BFF. Remaining browser, exact output compatibility and representative large export qualification. |
| F14 Product and site rights | PARTIAL | PASS for signed grants, scoped PostgreSQL reads/writes, FRN route fixtures, and Spark/Delta cache isolation | `auth.py`, `serving.py`, `forecast_serving.py`, `decision_store.py` and catalogue, FRN and BFF paths. HTTP end-to-end, reporting, shared budgets, permission revocation, and per-role/type workload remain open. |

Product grants now require a signed explicit wildcard for unrestricted access. Empty or missing grants deny
product data. A whole decision is hidden if any scenario product is outside the grant. Pre-aggregated
FreshRetailNet comparisons require unrestricted site and product access. The BFF copies CSV bytes without
re-encoding and the browser cache scope includes products, sites, datasets, roles and expiry. Existing demo
configuration needs explicit grants before migration. The launcher adds explicit grants to newly generated
synthetic accounts. It leaves existing account records intact. Previously issued tokens can remain authoritative
until expiry.

## Technology checks

| Technology | Status | Evidence or gap |
|---|---|---|
| Airflow | BLOCKED | Image findings below. |
| Great Expectations | PARTIAL | Spark generates distributed checks. GX evaluates bounded results and emits per-run evidence. Runtime use on the real mounted source remains unauthorized. |
| Grafana | BLOCKED | Four HIGH findings in Ubuntu candidate on the current database. |
| Prometheus | PARTIAL | Local LTS candidate passed a current image scan and an isolated self-scrape. Project integration and full runtime qualification remain open. |
| Metadata catalogue | PARTIAL | Authenticated capability registry exercised. Table schema, ownership, lineage, refresh, retention and policy catalogue remain open. |
| Spark | PASS within fixture scope | Isolated generated-row quality and KPI tests. |
| Kafka | Retained release evidence | Current transactional replay NOT TESTED. |
| Debezium | Retained release evidence | Current transactional replay NOT TESTED. |
| Delta Lake | Retained release evidence | New pinned-version read added to `run_silver_gold`. End-to-end gated publication and recovery NOT TESTED. |
| MLlib | Retained release evidence | Accepted model preserved. |
| MLflow | Retained release evidence | Current tool access and Airflow integration NOT TESTED. |

NiFi is an alternative to the existing CDC stack. MinIO is an optional storage change. No alternate
infrastructure was added for either. The local Next.js dashboard equivalence to the required BI interface
still needs full acceptance evidence. Academic dossier, presentation and individual contribution records remain open.

## Preliminary acceptance

| Test | Verdict | Evidence |
|---|---|---|
| R01 Historical plus transactional sale through Bronze/Silver/Gold | NOT TESTED | Retained STEP 03–06 and FRN reports. |
| R02 Replay without sales or stock inflation | NOT TESTED | Retained replay and Delta evidence. |
| R03 Incoherent data is detected | PARTIAL | Spark/GX rejects duplicates, invalid dates, wrong train provenance and conflicting hierarchy on generated data; malformed rows are quarantined and a corrected frame passes. |
| R04 Availability, risk and immobilized value | PARTIAL | Spark alert and episode fixture plus scoped PostgreSQL counts. Gold and browser reconciliation remain open. |
| R05 Time split and MLflow reference | NOT TESTED | Retained v1.0.0 MLflow/MLlib evidence. No new evaluation. |
| R06 Explainable and modifiable recommendation | PARTIAL | Formula/timing tests, retained live modifications and new frontend surfaces. Full workflow after scope changes pending. |
| R07 Human accept/reject recorded | PARTIAL | Earlier acceptance and new attempted unauthorized transitions. Fresh authorized transitions and persistence after restart pending. |
| R08 Airflow/Grafana execution and availability | BLOCKED | Required images and integrations lack qualification. |
| R09 Access prevention | PARTIAL | Isolated DB, signed product checks, catalogue, pre-aggregated fixtures and actual Spark/Delta cache isolation. Remaining across production-shaped HTTP, reporting and browser caches. |

## Verification and operator evidence

Commands ran from the recovered worktree. The private logs are in the original worktree at
`docs/evidence/compliance-cdc/`. Test image entrypoints were run with a readonly source bind. Spark and route
fixtures used `--network none`, `--cap-drop ALL`, `--read-only` and a tmpfs. No dataset bind was supplied.
Spark caps were 1–2 vCPU and 1.6–2.3 GiB; measured test wall times include Spark setup and teardown.

| Command inside its recorded execution environment | Exit | Observed result |
|---|---:|---|
| API image `python -B -m unittest discover -s tests/api -p 'test_*.py' -v` with `STOKORA_COMPLIANCE_DB_TEST=1` and the isolated compliance network | 0 | 9 passed, 1 Spark-only case skipped in this container. `continuation-f14-tests.log` |
| API image `python -B -m unittest discover -s tests/realdata -p 'test_*route*.py' -v` | 0 | 16 passed including scoped catalogue and concurrent immutable FRN snapshot replacement fixtures. |
| API image `python -B -m unittest discover -s tests/decision -p 'test_*.py' -v` | 0 | 12 passed for F08/F09. Earlier optimizer regression 20/20 retained in `f08/decision01_regression.log`. |
| Spark image `python -B -m unittest discover -s tests/realdata -p test_frn_quality.py -v` | 0 | 1 passed, 22.063 s. `continuation-quality-test.log` |
| Spark image `python -B -m unittest discover -s tests/api -p test_compliance_kpis_spark.py -v` with `STOKORA_COMPLIANCE_SPARK_TEST=1` | 0 | 2 passed, 20.298 s. Covers omitted dates and explicit missing days, product-grant changes after caching, multi-site and cross-tenant exclusion against temporary Delta tables. `continuation-kpi-test.log` |
| `node node_modules/typescript/bin/tsc --noEmit --incremental false` in `services/web` | 0 | Final type check passed. Earlier check found a required empty-state description, then passed after correction. |
| `docker compose -f infra/compose/stokora.yml -f infra/compose/compliance-isolated.yml -p stokora-cq config --quiet` | 0 | Validated with local placeholders. The first attempt without environment inputs failed on the required FRN serving directory variable. |
| Native PowerShell parser and isolated execution of the launcher’s `Ensure-EphemeralEnv` function | 0 | Four generated synthetic accounts each had the explicit wildcard. No existing environment file was changed. |
| Prometheus candidate `/bin/promtool check config /etc/prometheus/prometheus.yml` and `/bin/promtool query instant http://127.0.0.1:9090 up` | 0 | Valid default configuration and `up{job="prometheus"} = 1`. The test ran with no Docker network or published ports, a readonly root FS, 128 MiB RAM and temporary TSDB storage. `continuation-prometheus-smoke.log` |
| `git diff --check` | 0 | No whitespace errors. |
| Gitleaks 8.30.1 `dir --redact --no-banner /scan` on a changed-file snapshot without the private guide | 0 | No leaks. Tests and reports still require final commit-scope review. |

The 40 passing test cases above exclude retained suites and the separately listed Prometheus smoke test and static checks. New browser,
real CDC/Gold, complete recovery and load benchmarks were not demonstrated. The Spark test elapsed times
compare neither performance across versions nor peak memory.

## Security and remaining qualification

The API test image was `sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6`.
The Spark test image was `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7`.
Isolated DB image `sha256:25ab9d9a690aa8c5d2a2d7e026670d459cf597543291ea47f33ede0e96f444fd` served
`stokora_step09` with PostgreSQL system identifier `7718150972930867213`, volume `stokora_cq_pgdata`, and
internal network `stokora-cq_stokora-net`. Those image identifiers do not clear modified mounted application code.
`scripts/security/check_runtime_clearance.py --source-manifest` requires committed clean runtime source and the
role-specific approval record before the real pipeline can run.

Exact-image scans ran with Trivy 0.77.0, first with the pinned December 7 snapshot and then the current
December 11 database (updated 19:05:46 UTC, evidence `continuation-trivy-db-metadata.json`). The scan command used
`image --image-src docker --skip-db-update --skip-java-db-update --offline-scan --scanners vuln --pkg-types os,library --format json`.
Scanner exit 0 means a scan completed. Separately apply the zero CRITICAL and HIGH threshold to its findings.

| Candidate | Exact image ID | Critical / High | Evidence |
|---|---|---:|---|
| Airflow slim 3.4.1 Python 3.12 | `sha256:905da62be50f8121ff4ee61efd567bf196ac575dd86f5fce487fdb53ef06f4f8` | 3 / 120 | `continuation-current-airflow-3.4.1.json`. CVE-2026-6653 (libxml2), CVE-2026-143060 (linux-libc-dev) and CVE-2026-60002 (openssh-client) have no fixed-version field for the installed packages. Preliminary counts 5 / 237. |
| Grafana 13.4.0 Ubuntu | `sha256:65d9af843625316b85b9cb89aad4c70f12db7238630a1cc7e66a20fc94205855` | 0 / 4 | `continuation-current-grafana-ubuntu.json`. Two Ubuntu glibc findings for CVE-2026-136270 and two Tempo findings CVE-2026-21728 and CVE-2026-28377. Preliminary counts 0 / 2. |
| Prometheus 3.13.6 minimal candidate | `sha256:d1216f0e872762b73e7039e6aab3f1f554b1afe7eb2cc2c8ac69bbce757ef0dd` | 0 / 0 | `continuation-current-prometheus-lts.json`. Trivy inventoried `prometheus` (236 dependencies) and `promtool` (195). Isolated smoke passed. |

The published Grafana Ubuntu variant removes the Alpine results seen in the prior 0 CRITICAL / 9 HIGH scan,
with the Tempo findings still present. The previous Prometheus 3.16.0 result contained two HIGH findings for
the same `golang.org/x/net` vulnerability in both binaries. Prometheus 3.13.6 lists the dependency update. Both OCI
registries returned tag-not-found, so the minimal local image uses the published Linux amd64 binaries verified
against upstream SHA-256 `19b5624e7a7af7459131b8187264e2bc9a00babc5400b556c73134307985e7af`.
The build copied only the prior image CA bundle into the scratch base. The candidate recipe is retained as
`continuation-prometheus.Dockerfile` with the scan and test evidence. The candidate was not promoted or wired to
the released stack. [Prometheus release](https://github.com/prometheus/prometheus/releases/tag/v3.13.6)
· [Grafana Ubuntu download](https://grafana.com/grafana/download?edition=oss&platform=docker)
· [Grafana Tempo dependency issue](https://github.com/grafana/grafana/issues/134858)
· [Airflow version support](https://airflow.apache.org/docs/apache-airflow/stable/installation/supported-versions.html)

Remaining work includes complete candidate SBOM and runtime qualification, a compatible Airflow image,
a Grafana release clearing both findings, exact-source authorization, scoped browser/analytics/CSV acceptance,
table catalogue and governance, and the full R01–R09 and academic gates. Review Spark validation cost at
representative scale, F09 race/replay behavior, and permission revocation before proceeding to a release.
