# BUSINESS-01 Performance Baseline (A01 & A02 Silver/Gold Analytical Marts)

**Milestone:** BUSINESS-01 — Silver/Gold Business Integration & Analytical Intelligence
**Date:** 2026-12-08
**Branch:** `gemini/business01` (uncommitted, branched from DATA-01 local commit `e48d5d691cacf0144aa26601f9ae7f0a82ac7c1f` on `gemini/data01`)
**Candidate Image:** `stokora-spark:business01-s1` (`sha256:c200506f520590612e64661b6b20aeb8bb9d55de9b4a9431cc544c3373148cb5`, `1,823,073,935` bytes)
**Execution Constraints:** `--network none --memory 3328m --cpus 2 --read-only`, `local[2]`, 3 Spark SQL thread-pool caps of 16, `pids_limit: 512`.

---

## 1. End-to-End Materialized Profile Benchmarks (`test-business01-marts.log`)

Executed against the existing DATA-01 materialized datasets (`${USERPROFILE}\Documents\STOKORA\docs\evidence\data-01\datasets`):

| Metric | `business_demo` (730d, 2 cycles) | `seasonal_ml` (1,096d, 3 cycles) |
|---|---:|---:|
| Dataset ID | `simulator:sim-spec-v1-business_demo-42` | `simulator:sim-spec-v1-seasonal_ml-42` |
| Observable Input Records | `117,666` | `176,592` |
| Batch Bronze Ingestion (`import_business_sim.py`) | `7.057 s` | `7.680 s` |
| Bronze-to-Silver (`build_silver_business`) | `2.062 s` | `2.069 s` |
| Silver-to-Gold (6 KPI Marts + Manifest) | `10.733 s` | `13.356 s` |
| Total `publish_business_marts` Duration | **`14.131 s`** | **`16.667 s`** |
| Gold Output Files / Storage Footprint | `51` files / `923,668 B` (`902 KiB`) | `51` files / `1,295,945 B` (`1.24 MiB`) |
| `silver_business_quarantine` Rows | `0` | `0` |
| Authorized A01 Query Latency (`stock_risk_product_site`, `SIM_A`) | **`0.399 s`** | **`0.478 s`** |
| Authorized A02 Query Latency (`sales_event_metrics`, `SIM_A`, `CAT_HOME`) | **`0.304 s`** | **`0.292 s`** |

- **Container Peak Memory (`memory.peak` across oracle + both materialized profiles):** **`1,855,340,544 B` (`1,769.4 MiB`, `53.2%` of `3,328 MiB`)**.

---

## 2. Published Gold Mart Row Counts

| Gold Mart | `business_demo` (730d) | `seasonal_ml` (1,096d) |
|---|---:|---:|
| `inventory_daily_metrics` (A01) | 58,400 | 87,680 |
| `inventory_period_metrics` (A01) | 1,920 | 2,880 |
| `stock_risk_product_site` (A01) | 80 | 80 |
| `sales_seasonal_metrics` (A02) | 640 | 960 |
| `sales_event_metrics` (A02) | 128 | 128 |
| `product_seasonal_rankings` (A02) | 160 | 160 |
| `silver_business_quarantine` | 0 | 0 |
