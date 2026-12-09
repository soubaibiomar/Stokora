# STOKORA — Final Security & Supply-Chain Status

- **Date:** `2026-12-09`
- **Scanner:** Pinned `aquasec/trivy:0.77.0` offline against `2026-12-07` DB snapshot (`docs/evidence/sec-01-cycle02-claude/trivy-cache-20261207`) + `zricethezav/gitleaks:v8.30.1`.
- **Policy:** Strict **zero-CRITICAL and zero-HIGH** for canonical and production eligibility. **Zero waivers, zero suppressions.**

## 1. Before / After Supply-Chain Comparison (STEP 11 -> STEP 12A)

| Component | STEP 11 Image | STEP 11 (CRIT / HIGH) | STEP 12A Candidate (Digest) | STEP 12A (CRIT / HIGH) | Status |
|---|---|---|---|---|---|
| PostgreSQL 16.16 UBI | `stokora-postgres:sec01-cycle05-f1` | `0 / 0` | Unchanged | `0 / 0` | **CLEAN** |
| Kafka Alpine | `stokora-kafka:sec01-cycle05-f1` | `0 / 0` | Unchanged | `0 / 0` | **CLEAN** |
| Debezium Connect | `stokora-connect:sec01-cycle05-f1` | `0 / 0` | Unchanged | `0 / 0` | **CLEAN** |
| Next.js Frontend | `stokora-web:step10-s1` | `0 / 0` | Unchanged | `0 / 0` | **CLEAN** |
| Spark / API Runtime | `stokora-api:step11-s1` | `0 / 24` (`16` distinct JVM) | Unchanged (`0` new CVEs) | `0 / 24` (`16` distinct JVM) | **Isolated Synthetic Dev Only; Canonical/Prod BLOCKED** |
| Prometheus | `prom/prometheus:v3.2.1` | `4 / 108` (`2 / 52` distinct) | `prom/prometheus:v3.16.0` (`sha256:e0498764…`) | **`0 / 2`** (`0 / 1` distinct: `CVE-2026-78661` in `golang.org/x/net v0.61.0`, fixed `0.62.0`) | **BLOCKED (zero-HIGH)** |
| Grafana | `grafana/grafana:11.5.2` | `9 / 143` (`6 / 79` distinct) | `grafana/grafana:13.4.0` (`sha256:0dcf4655…`, Alpine 3.24.4) | **`0 / 9`** (`0 / 5` distinct) | **BLOCKED (zero-HIGH)** |
| Apache Airflow | `apache/airflow:slim-2.10.5-python3.12` | `30 / 445` (`19 / 213` distinct) | `apache/airflow:slim-3.4.0-python3.12` (`sha256:2d3e42b9…`, Debian 13.7) | **`6 / 460`** (`6 / 297` distinct) | **BLOCKED** |
| Apache Superset | `apache/superset:4.1.1` | `32 / 1896` (`22 / 1482` distinct) | `apache/superset:6.1.0` (`sha256:16b50bbe…`, Debian 12.15) | **`21 / 876`** (`20 / 648` distinct) | **BLOCKED** |

## 2. Application & Infrastructure Security Controls (Verified PASS)
- **Authentication & Authorization:** Server-derived HS256 JWT (`services/api/auth.py`), HttpOnly BFF session cookie (`services/web`), RBAC/ABAC enforcing `403` on analyst approval and cross-tenant (`SIM_B -> SIM_A`) access.
- **Database Isolation:** PostgreSQL `scram-sha-256`, append-only `step09.decision_audit_log` (`UPDATE/DELETE/TRUNCATE` revoked), and PostgreSQL Row-Level Security (`pol_sim_a`, `pol_sim_b`, `DELETE` denied `42501`) on `stokora_reporting`.
- **Container Hardening:** `read_only: true`, `cap_drop: ["ALL"]`, `no-new-privileges:true`, localhost-only port bindings, zero Docker socket mounts.
- **Secrets Hygiene:** Gitleaks `v8.30.1` returned `0` leaks across all STEP 11/12 code, manifests, dashboards, and documentation; ephemeral credentials generated outside Git.
