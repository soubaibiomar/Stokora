# STOKORA — Final Honest Limitations & Open Blockers

1. **Supply-Chain Security Blockers (Canonical & Production `BLOCKED`):**
   - `stokora-api:step11-s1` / `stokora-spark:step09-s1`: `0` CRITICAL, `24` HIGH (`16` distinct upstream Spark/Hadoop/Delta/Netty JVM CVEs).
   - `prom/prometheus:v3.16.0`: `0` CRITICAL, `2` HIGH (`1` distinct: `CVE-2026-78661` in `golang.org/x/net v0.61.0`).
   - `grafana/grafana:13.4.0`: `0` CRITICAL, `9` HIGH (`5` distinct).
   - `apache/airflow:slim-3.4.0-python3.12`: `6` CRITICAL (`6` distinct), `460` HIGH (`297` distinct).
   - `apache/superset:6.1.0`: `21` CRITICAL (`20` distinct), `876` HIGH (`648` distinct).
   - Under the zero-CRITICAL / zero-HIGH policy, **no waivers or suppressions** are granted.
2. **Synthetic Data Scope Only:** All KPIs, forecasts, and optimization recommendations use controlled synthetic data (`simulator:sim-spec-v1-seasonal_ml-42`). No real-world commercial accuracy or generalization is claimed.
3. **Stockout Censoring on P01:** Observed fulfilled sales during stockouts underestimate true demand (censored MAE `10.5988` vs uncensored MAE `2.9181`). Warnings are surfaced explicitly.
4. **Visual Conformity (`NOT VERIFIED`):** The five original external visual reference images (Inventa, Lavender, Master Minds, Orbix, Maglo) were unavailable for side-by-side comparison.
5. **External Production Gates Unverified:** Enterprise IdP/OIDC, TLS termination with CA-managed certificates, off-host disaster recovery, real M5/commercial data licensing, and production SLO calibration remain outside V1 academic scope.
6. **D01 Reporting Projection (`PASS` in isolated ephemeral PG16; full Compose stack run pending):** `pipelines/reporting/project_to_postgres.py` previously projected only the 4 Delta Gold/Forecast tables (`stock_performance_a01`, `commercial_events_a02`, `forecasts_7d_p01`, `seasonal_predictions_p02`) and ignored `STOKORA_DECISION_DB_*`, leaving `reporting.decisions_summary_d01` at `0` rows. On 2026-12-20, `project_to_postgres.py` was patched to read `step09.decisions` (converting integer centimes to 2-decimal MAD) and atomically populate + reconcile `reporting.decisions_summary_d01` inside the same ACID transaction. Verified by `tests/reporting/test_decisions_projection.py` (`5/5 PASS`) and a live ephemeral PostgreSQL 16 test (`stokora-postgres:sec01-cycle05-f1` + `stokora-api:rd2-sec01-d2`: `0 → 2` rows, exact MAD conversion `5000.00`/`1234.56` and `2500.50`/`999.00`, `all_match=true`, exit `0`). Re-running against the persistent `stokora_app_pgdata` volume happens on next `scripts/stokora.ps1 -Action refresh-reporting`.
