# STOKORA — DATA-01 Synthetic Business Dataset Data Dictionary

**Generator:** `pipelines/generators/business_dataset.py` (`GENERATOR_VERSION = "sim-spec-v1.0"`)
**Batch Bronze Ingestion:** `pipelines/batch/import_business_sim.py`
**Provenance Namespace:** `simulator:sim-spec-v1-<profile>-<seed>` (strictly disjoint from `m5` and `m5_fixture`).

---

## 1. Configured Profiles

| Profile | Tenants | Sites/Tenant | Products/Tenant | Categories | Date Range | Days | Daily Sales Rows | Intended Use |
|---|---:|---:|---:|---:|---|---:|---:|---|
| `ci_small` | 2 | 2 | 6 | 3 | `2024-01-01..2024-04-29` | 120 | 2,880 | Fast CI & unit/integration tests |
| `business_demo` | 2 | 2 | 20 | 4 | `2024-01-01..2025-12-30` | 730 | 58,400 | `sim-spec-v1` 2-cycle business demo |
| `seasonal_ml` | 2 | 2 | 20 | 4 | `2023-01-01..2025-12-31` | 1,096 | 87,680 | 3-annual-cycle seasonal ML prep (P02) |
| `scale_rep` | 2 | 4 | 40 | 4 | `2023-01-01..2025-12-31` | 1,096 | 350,720 | Representative scalability tests |

---

## 2. Generated Tables

1. **`sim_sites.csv`** (observable): `dataset`, `tenant_id`, `site_id`, `region_code`, `calendar_region`, `timezone`, `is_simulated`, `available_at`.
2. **`sim_product_catalog.csv`** (observable): `dataset`, `tenant_id`, `product_id`, `category_id`, `unit` (`each`), `unit_acquisition_cost`, `sell_price`, `currency` (`MAD`), `product_priority_tier` (`A`/`B`/`C`), `launch_date`, `supplier_id`, `is_simulated`, `available_at`. Invariant: `0 < unit_acquisition_cost < sell_price`.
3. **`sim_calendar_events.csv`** (observable): `dataset`, `business_date`, `day_of_week`, `month`, `quarter`, `season_label`, `holiday_flag`, `holiday_name`, `commercial_event_flag`, `commercial_event_name`, `event_type`, `region_code`, `event_start_date`, `event_end_date`, `calendar_source_type` (`simulated`), `is_simulated`, `available_at`.
4. **`sim_sales_daily.csv`** (observable): `dataset`, `tenant_id`, `site_id`, `product_id`, `business_date`, `units_sold` (`each`, blank if missing), `unit`, `is_missing_observation`, `stockout_censored`, `is_simulated`, `available_at`.
5. **`sim_demand_ground_truth.csv`** (**simulator-only evaluation table — NEVER ingested into observable Bronze or used as a training feature**): `dataset`, `tenant_id`, `site_id`, `product_id`, `business_date`, `latent_demand_units`, `fulfilled_units`, `unfulfilled_demand_units`, `is_simulated`.
6. **`sim_inventory_daily.csv`** (observable): `dataset`, `tenant_id`, `site_id`, `product_id`, `business_date`, `opening_inventory`, `incoming_receipts`, `stock_adjustments`, `fulfilled_sales`, `closing_inventory`, `expected_receipts`, `safety_stock_units`, `coverage_days`, `is_stockout`, `is_overstock`, `is_simulated`, `available_at`. Invariants: `closing_inventory == opening_inventory + incoming_receipts + stock_adjustments - fulfilled_sales` and `closing_inventory >= 0`.
7. **`sim_supplier_constraints.csv`** (observable): `dataset`, `tenant_id`, `site_id`, `product_id`, `supplier_id`, `unit_acquisition_cost`, `lead_time_days` (`2..7`), `moq_units`, `order_multiple`, `safety_stock_days`, `product_priority_tier`, `currency`, `is_simulated`, `available_at`.
8. **`sim_budget_scenarios.csv`** (observable): `dataset`, `tenant_id`, `site_id`, `scenario_id`, `scenario_regime` (`feasible` / `constrained` / `infeasible`), `budget_cap`, `currency`, `approval_status` (`pending_human_approval`), `is_simulated`, `available_at`.
9. **`manifest.json`**: Deterministic metadata including `dataset`, `generator_version`, `profile`, `seed`, `is_simulated`, `date_range`, `total_bytes`, and per-table `rows`, `bytes`, `sha256`, and `columns`.
