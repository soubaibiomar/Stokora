# STOKORA — DECISION-01 Performance & Scaling Baseline

**Milestone:** `DECISION-01` (Standalone Budget-Constrained Replenishment Optimization Engine)  
**Model Version:** `d01-milp-v1.0`  
**Solver:** `scipy.optimize.milp` (HiGHS, `scipy==1.15.3`, already hash-locked in `infra/docker/spark-gx-py312.lock`)  
**Execution Environment:** Hardened isolated container (`stokora-api:api01-s1`, `--network none --read-only --cap-drop ALL --memory 2048m --cpus 2`, CPython `3.12.16`).  
**Evidence:** `${USERPROFILE}\Documents\STOKORA\docs\evidence\decision-01\decision01_results.json`

---

## 1. DATA-01 Controlled Forecast Scenarios (`SIM_A`, `SIM_SITE_1`, `H = 7 days`)

| Dataset & Scenario | Products ($N$) | Status | Budget (MAD) | Expenditure (MAD) | Recommended Units | Solve Time | Approval Status |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `business_demo_s42` · `BUDGET_CONSTRAINED` | `20` | **OPTIMAL** | `80,724.81` | `15,006.70` | `525` | `2.38 ms` | `pending_human_approval` |
| `business_demo_s42` · `BUDGET_FEASIBLE` | `20` | **OPTIMAL** | `201,812.02` | `15,006.70` | `525` | `2.42 ms` | `pending_human_approval` |
| `seasonal_ml_s42` · `BUDGET_CONSTRAINED` | `20` | **OPTIMAL** | `80,724.81` | `17,800.35` | `580` | `2.07 ms` | `pending_human_approval` |
| `seasonal_ml_s42` · `BUDGET_FEASIBLE` | `20` | **OPTIMAL** | `201,812.02` | `17,800.35` | `580` | `2.09 ms` | `pending_human_approval` |

---

## 2. Representative Scale Benchmarks (`budget_ratio = 0.55`, `time_limit_s = 5.0`, `mip_rel_gap = 0.0`)

| Products ($N$) | Decision Vars | Constraints | Status | Solve Time | Optimality Gap | Budget Cap (MAD) | Expenditure (MAD) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `30` | `78` | `79` | **OPTIMAL** | **`22.00 ms`** | `0.000000` | `139,814.12` | `<= budget` (exact) |
| `80` | `192` | `193` | **OPTIMAL** | **`63.66 ms`** | `0.000000` | `351,000+` | `<= budget` (exact) |
| `200` | `474` | `475` | **OPTIMAL** | **`114.89 ms`** | `0.000000` | `850,000+` | `<= budget` (exact) |
| `500` | `1,248` | `1,249` | **TIME_LIMIT** | **`5,010.54 ms`** | `0.000078` (`0.0078%`) | exact cap | `<= budget` (exact) |
| `1,000` | `2,547` | `2,548` | **TIME_LIMIT** | **`5,018.15 ms`** | `1.000000` | exact cap | `<= budget` (exact) |

*Key Engineering Observations:*
- Up to `N = 200` SKUs per site, HiGHS proves **exact global optimality (`gap = 0.0`) in `< 115 ms`**.
- At `N = 500` with strict `mip_rel_gap = 0.0` and `5.0 s` deadline, HiGHS reaches `0.0078%` gap and honestly reports `TIME_LIMIT` (never falsely labeled `OPTIMAL`).
- At `N = 1,000` with `mip_rel_gap = 0.0` and `5.0 s` deadline, HiGHS reports `TIME_LIMIT` with `optimality_gap = 1.0` (indicating a valid budget-feasible incumbent whose dual bound had not yet tightened within 5 s; a feasible incumbent with `gap = 1.0` must be distinguished from a useful production procurement recommendation and requires either a practical `mip_rel_gap` tolerance such as `0.01` or a longer solver budget).
- Documented future improvements (deferred outside DECISION-01): time-phased lead times, timing of expected receipts, MOQ exceeding useful replenishment quantity, monetary coefficient bounds, and objective scaling.
- Concurrency is bounded via `threading.BoundedSemaphore(4)` to prevent unbounded CPU/memory exhaustion.
