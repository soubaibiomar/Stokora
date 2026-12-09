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
6. **Non-Empty D01 Reporting Projection Column Note:** During STEP 12 live verification, `decisions_summary_d01` remained `0` rows after `project_to_postgres.py` because `project_to_postgres.py` currently projects the 4 Delta Gold/Forecast tables (`stock_performance_a01`, `commercial_events_a02`, `forecasts_7d_p01`, `seasonal_predictions_p02`) while operational D01 decisions live in `stokora_step09.decisions` (`32` rows verified by `pg_dump`/`pg_restore`). Extending `project_to_postgres.py` to also copy `step09.decisions` into `reporting.decisions_summary_d01` is a minor follow-up item.
