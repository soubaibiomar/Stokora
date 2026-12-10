# STOKORA business traceability matrix

Maps each approved [business requirement](BUSINESS_REQUIREMENTS.md) to sources, data, implementation, steps, algorithms, interfaces and tests. Established 2026-12-07 (SEC-01 Cycle 04).

**Status words:** PASS, PARTIAL, FAIL, NOT TESTED, BLOCKED, PLANNED, N/A. A status applies only to the scope written next to it.

Several things are not yet numbered in the roadmap: the future business-logic milestone, the API and the frontend. They are named here, not given step numbers.

## 1. Current data inventory (as implemented)

| Data | Where | Origin | Notes |
| --- | --- | --- | --- |
| Daily unit sales by tenant, dataset, site, product | Gold `sales_daily`, `sales_weekly`, `product_store_metrics` (`pipelines/gold/publish.py`) | `m5_fixture`, `SIM_M5`, operational CDC fixture | Synthetic or fixture only. Real M5 is restricted. |
| Products, sites | Gold `products`, `stores` | Same | No category dimension in Gold |
| Lag feature | Gold `forecast_features` (`lag_quantity`) | Same | STEP 07 builds its own feature set |
| Simulated stock position and stock-out/overstock flags | Gold `stock_snapshot_simulated`, `stock_movement` | `simulator:sim-v1-42` | Scenario rule: 5 units/day; overstock above 20 days coverage. Not a business definition. |
| Selling price | M5 `sell_price` (Bronze), event `unit_price_minor` | Fixture, synthetic | Gold `price` is null: no verified availability history. Selling price only. |
| Calendar | M5 `calendar.csv`: only `d`, `date`, `wm_yr_wk` imported (`pipelines/adapters/m5.py`) | Fixture | M5 event and SNAP columns are **not imported** |
| Category | M5 `cat_id`, `dept_id` read by the adapter | Fixture | Not propagated to Gold; "category reporting requires an approved dimension" |
| Initial inventory, suppliers with `lead_time_days` (2–7) | Simulation tables (`pipelines/generators/transactions.py`) | Synthetic, MAD | No supplier cost, no minimum order, no receipts |
| Purchase order decision | Event type `purchase_order_approved` | Schema only | The generator emits none |
| Acquisition cost, budget, expected receipts, safety stock policy, product priority, holiday calendar, commercial events | — | **Absent** | Must be sourced or explicitly simulated and approved |

## 2. Matrix

| Item | A01 BI: stock-outs / overstock | A02 BI: seasonality, holidays, events | P01 ML: 7-day demand | P02 ML: seasonal increase | D01 Optimisation décisionnelle: budgeted replenishment |
| --- | --- | --- | --- | --- | --- |
| Existing source requirements | Data contract (`contracts/data.md`): unavailable cost KPIs stay unavailable. Event contract `stock_movement`. | M5 calendar contract (adapter); data contract | STEP 07 feature dictionary; [STEP 08 entry contract](../STEP_08_ENTRY_CONTRACT.md) | STEP 08 entry contract (chronological splits) | Event contract `purchase_order_approved`; AGENTS.md §10–11 (no automatic orders) |
| Existing Gold tables | `sales_daily`, `sales_weekly`, `product_store_metrics`, `stock_snapshot_simulated`, `stock_movement` | `sales_daily`, `sales_weekly`, `products`, `stores` | `sales_daily` (input), `forecast_features` | `sales_daily` | `stock_snapshot_simulated` (synthetic), none for cost or budget |
| Available fields | quantity, day, site, product, tenant, simulated stock quantity, coverage_days, simulated flags | product, site, day (period, weekday, month, derivable season) | sales history, lags, means, trend, weekday, month, `historical_price` (fixture only) | sales history, weekday, month | simulated inventory, synthetic lead time, STEP 07 baseline forecasts |
| Missing data | Real stock observations; acquisition cost (rotation, immobilized value); approved rupture and overstock definitions; listing status | **Category** in Gold; **holiday calendar**; **commercial events** (M5 event columns not imported); approved season definition | Gold price with availability history; calendar events; real data rights | At least two annual cycles; holiday/event calendar; definition of "significant"; comparison period | Acquisition cost; budget; expected receipts; safety-stock policy; product priority; supplier constraints |
| Existing implementation | Quantités vendues; simulated stock-out/overstock flags | Sales by product/site/day/week | Three baselines (naive, seasonal naive, 7-day moving average), horizon 1–7, frozen benchmark | None | None |
| Implementation status | **PARTIAL**: quantities PASS (synthetic scope). Rupture/surstock rates PARTIAL (simulated rule only). Availability PLANNED. Rotation and immobilized value **BLOCKED** (no acquisition cost). | **PARTIAL**: product, site, period PASS. Season PLANNED. Category, holiday, commercial event **BLOCKED** (missing data). | **PARTIAL**: STEP 07 frozen baselines PASS; STEP 08 isolated synthetic Spark MLlib (`mllib_gbt_regressor` MAE `3.0578`, `-16.47%` vs best baseline), MLflow `3.18.0`, and atomic Delta forecast marts **PASS** (owner-authorized isolated synthetic dev). API/UI & real data rights **PLANNED/BLOCKED**. | **PARTIAL**: STEP 08 isolated synthetic seasonal models (`p02_rf_regressor` demand MAE `1.3356`, `p02_logistic_classifier` F1 `0.8312`, experimental `+20%` threshold) & Delta mart **PASS**. Business threshold calibration, API/UI & real data rights **PLANNED/BLOCKED**. | **PARTIAL**: standalone HiGHS MILP engine (`DECISION-01`) + STEP 08 forecast mart compatibility **PASS** (synthetic). API, approval workflow & real data **PLANNED/BLOCKED**. |
| Planned implementation | Gold KPI marts with approved definitions; real or approved simulated stock source; cost source | Category dimension from a validated mapping; versioned holiday and event calendar with availability dates; season definition | MLlib model in STEP 08 compared to the frozen baseline; approved price/calendar features with availability | Uplift classifier or forecast-based uplift with a calibrated threshold | Optimization service producing ranked, integer recommendations with stated assumptions, for human approval |
| Relevant steps | STEP 06 (Gold), future business-logic milestone, future frontend | STEP 02 (adapter), STEP 06, future business-logic milestone | STEP 07 (baseline), STEP 08 (MLlib, BLOCKED) | STEP 08+ | Future business-logic milestone (after STEP 08) |
| Algorithms | Aggregations and ratios; window functions | Group-by aggregation; seasonal decomposition (STL); comparison against matched control periods, reported as association | Baselines; MLlib regression (e.g. gradient-boosted trees) on lag/calendar/price features; chronological validation | Forecast of seasonal versus comparison period with prediction intervals; classification with an approved significance definition | Integer linear programming (bounded knapsack with lead-time and safety-stock constraints); greedy priority baseline |
| API requirements | Tenant/site-scoped read of KPI marts with unit, period, snapshot ID and `simulated` flag; server-side authorization | Same, plus dimension filters; label results "association observée" | Read forecasts by `forecast_run_id`, horizon, method, coverage and fallback | Read flagged products with uncertainty and definition version | Submit budget and constraints; read the recommendation with assumptions; record a human approval (`purchase_order_approved`); no automatic order |
| UI requirements | French dashboard: product × site × period heat map, stock-out and overstock rankings; no fake KPIs; unavailable KPIs shown as unavailable with the reason | Seasonal and event views with an association caveat | Forecast chart with interval, baseline comparison, data freshness | Seasonal alert list with confidence | Recommendation table, budget consumption, assumption panel, approval action |
| Functional acceptance tests | Two-tenant isolation; rates checked against a hand-computed fixture; unavailable KPIs return "indisponible" rather than 0; `simulated` propagated | Dimension joins keep tenant and dataset; holiday join uses availability dates; no causal wording | Frozen STEP 07 parity unchanged; identical eligible keys; leakage tests; MAE/WAPE against baselines | Chronological backtest across ≥ 2 seasons; threshold justified; calibration | Constraint satisfaction (budget, integers, lead time); optimality gap on small instances against an exact solver; no order without approval |
| Performance acceptance tests | Matrix F1 (driver-side `take(10001)`), J3, A3; query latency per mart at a representative volume | Same | Matrix I2 (forecast duration), I3 (training cost) | I3 | Solve time against problem size (products × sites); budget scaling |
| Current test status | Quantities PASS (Gold 6 → 4 → 6, oracle); others NOT TESTED | NOT TESTED | Frozen parity PASS (Cycle 04 regression); model NOT TESTED | NOT TESTED | NOT TESTED |

## 3. Preserved limitations relevant to these requirements

These bounds stay in place until a scalable replacement is implemented and verified ([performance matrix](../standards/PERFORMANCE_ACCEPTANCE_MATRIX.md)):
* ~~Gold driver-side collection with a 10,000-row source limit (`read_source`, F1).~~ **Resolved in SCALE-01** (`pipelines/silver/distributed.py`, `pipelines/gold/publish.py`: distributed Spark SQL verified to 500,000 CDC Bronze rows; explicit bound `STOKORA_GOLD_MAX_SOURCE_ROWS=1_000_000`).
* ~~pandas-based data-quality validation.~~ **Resolved in SCALE-01** (`pipelines/quality/silver.py`: distributed Spark SQL 11-expectation gate matching pandas GX).
* Fixed Spark `local[2]` single-node parallelism (appropriate for local CPU-only prototype; cluster scaling is future work).
* ~~Full snapshot recomputation on every publish~~ **Resolved in SCALE-02** (`pipelines/gold/incremental.py`, `pipelines/gold/publish.py`: incremental CDC delta recomputation with affected-key/series closure, explicit full-rebuild fallback, and bit-for-bit oracle parity; `2.15×` faster at 500k rows / `0.1%` delta).
* ~~Delta snapshot accumulation without `VACUUM` on protected volumes~~ **Compaction qualified in SCALE-02** (`pipelines/storage/maintenance.py`: non-destructive Delta `OPTIMIZE` under `writer_lock` with logical checksum parity, `20 → 1` active files at `1.96M` rows; destructive `VACUUM` remains blocked on owner approval).
* Bounded Kafka batches (`maxOffsetsPerTrigger=1000`, `MAX_BATCH=10_000`).

A01 and A02 at real volume now have distributed Spark Gold aggregation and quality validation (SCALE-01A/B), while remaining blocked on real data rights, acquisition cost, category dimension, and holiday/event sources.

## 4. SEC-01 Cycle 05 review (2026-12-08)

The five statements were re-verified verbatim (one exact match each in [BUSINESS_REQUIREMENTS.md](BUSINESS_REQUIREMENTS.md)); D01 now carries its approved label, *Optimisation décisionnelle*. No requirement was implemented in SEC-01, no M5 data was imported, and no cost, supplier, holiday or budget data was invented. Statuses are unchanged: A01 PARTIAL, A02 PARTIAL, P01 PARTIAL, P02 PLANNED, D01 PLANNED.

Runtime impact for P01/P02: if the owner adopts the UBI 10 Spark candidate, STEP 08 MLlib work would run on CPython 3.12 and OpenJDK 21 instead of CPython 3.13 and Temurin 17. Frozen STEP 07 parity must be re-proved on whichever runtime is adopted (see the [Cycle 05 audit](../../reports/audits/SEC_01_CYCLE_05.md)). CDC freshness ([cdc_health](../../scripts/ops/cdc_health.py)) is a prerequisite for any dashboard claiming data freshness (A01, A02 UI rows).

## 5. SCALE-01 through STEP 10 review (2026-12-08)

The five approved business requirements (A01, A02, P01, P02, D01) remain preserved verbatim and are ALL now live end-to-end in isolated synthetic Docker environments through the complete French Next.js + GSAP application (`services/web/`, `stokora-web:step10-s1`, `0C/0H/0M/0L`) backed by FastAPI (`23` routes), Delta Lake, Spark MLlib, HiGHS MILP, and PostgreSQL `16.16` UBI: **A01 PARTIAL**, **A02 PARTIAL**, **P01 PARTIAL**, **P02 PARTIAL**, **D01 PARTIAL** (isolated synthetic E2E **PASS**; real M5 data rights, production IdP, P02 threshold calibration, owner visual review, and SEC-01 JVM supply-chain clearance remain **BLOCKED/PLANNED/NOT VERIFIED**). See [STEP 10 acceptance](../../reports/audits/STEP_10_ACCEPTANCE.md) and [STEP 09 acceptance](../../reports/audits/STEP_09_ACCEPTANCE.md).

---

## STEP 11 Traceability Addendum (Airflow, Superset BI, Prometheus & Grafana — `2026-12-08`)

| Requirement | Airflow DAG | Reporting Table (PostgreSQL RLS) | Superset French Dashboard | Prometheus / Grafana Observability |
|---|---|---|---|---|
| **A01** | `stokora_batch_ingestion` -> `stokora_gold_refresh` -> `stokora_reporting_refresh` | `reporting.stock_performance_a01` (`80` rows: `40` `SIM_A`, `40` `SIM_B`) | `STOKORA — A01 Performance & Risque Stock` (`id=1`) | `stokora_reporting_projection_rows`, Grafana `01`, `02`, `04` |
| **A02** | `stokora_batch_ingestion` -> `stokora_gold_refresh` -> `stokora_reporting_refresh` | `reporting.commercial_events_a02` (`128` rows: `64` `SIM_A`, `64` `SIM_B`) | `STOKORA — A02 Événements Commerciaux` (`id=2`) | `stokora_reporting_projection_rows`, Grafana `01`, `02`, `04` |
| **P01** | `stokora_forecast_inference` (no auto-retrain; explicit `unavailable` when calendar missing) | `reporting.forecasts_7d_p01` (`1026` rows: `519` `SIM_A`, `507` `SIM_B`) | `STOKORA — P01/P02 Prévisions 7 Jours & Saisonnières` (`id=3`) | `stokora_p01_locked_test_mae`, `stokora_p01_locked_test_wape`, Grafana `05` |
| **P02** | `stokora_forecast_inference` | `reporting.seasonal_predictions_p02` (`320` rows: `160` `SIM_A`, `160` `SIM_B`) | `STOKORA — P01/P02 Prévisions 7 Jours & Saisonnières` (`id=3`) | `stokora_p02_locked_test_f1`, Grafana `05` |
| **D01** | `stokora_reporting_refresh` (human approval required; no automatic orders) | `reporting.decisions_summary_d01` | `STOKORA — D01 Synthèse Décisions Réapprovisionnement` (`id=4`) | `stokora_solver_duration_seconds_*`, `stokora_db_tx_commits_total`, Grafana `04`, `05` |

## REAL-DATA V2 addendum — FreshRetailNet-LT (`2026-12-09`)

The five questions are unchanged. Real-data coverage (details: `docs/data/REAL_DATASET_CAPABILITY_MATRIX.md`):

| Question | FreshRetailNet-LT | Evidence | Gap |
|---|---|---|---|
| A01 | Partial | stockout frequency/duration/availability/hourly profile implemented in Gold, verified on synthetic fixture (Spark 5/5); full-data stockout exposure measured on host (22.16 % of 06–22 h hours) | overstock, turnover, immobilized value unavailable (no stock quantity or value); real Gold publication BLOCKED |
| A02 | Partial | daily/monthly sales, non-working days, activity and discount bands in Gold (observed association) | no currency revenue; real publication BLOCKED |
| P01 | Partial | host baselines on 2 chronological folds (MA7 WAPE 0.357 / 0.330); eval split locked | MLlib + MLflow BLOCKED |
| P02 | Partial | 2 annual cycles at dataset level; 6,592 / 10,005 series with lag-364 week | classification models BLOCKED; annual claims not supported yet |
| D01 | Unavailable | normalized sales, no stock/cost/supplier | physical purchasing recommendation impossible from this source |
