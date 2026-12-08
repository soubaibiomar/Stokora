# STOKORA Synthetic Dataset Specification (Pre-STEP 08)

**Version:** `sim-spec-v1.0` (implemented in DATA-01, 2026-12-08 — see `pipelines/generators/business_dataset.py`, `pipelines/batch/import_business_sim.py`, and [DATA_01_DICTIONARY.md](DATA_01_DICTIONARY.md))
**Purpose:** Define an authoritative, deterministic, 100% synthetic retail dataset specification capable of exercising **A01, A02, P01, P02, and D01** without importing unauthorized Kaggle M5 data or fabricating real-world business claims.

---

## 1. Governance & Provenance Boundary

- **Strict separation from real M5:** Every generated record MUST set `is_simulated = true` and `dataset = "simulator:sim-spec-v1-<seed>"`. Never mix synthetic identifiers with `dataset = "m5"` or `m5_fixture`.
- **Deterministic reproducibility:** All random draws use an explicit integer seed (`seed = 42` default) and record `generator_version`, `seed`, and SHA-256 input manifest hash.
- **Temporal availability (`available_at`):** Every price, calendar, event, stock, and supplier record carries an explicit UTC `available_at` timestamp so point-in-time feature joins (`available_at <= origin_timestamp`) remain strictly leakage-free.
- **No silent fabrication:** Synthetic acquisition costs, budgets, holidays, and lead times are explicitly labeled `is_simulated = true` and `origin = "synthetic_spec_v1"`.

---

## 2. Dataset Dimensions & Scale Profiles

| Dimension | Minimum Functional Profile (CI / Local) | Scale Qualification Profile (Future STEP 08+) |
|---|---|---|
| Tenants | 2 (`SIM_A`, `SIM_B`) with overlapping SKU codes to test isolation | 2–4 tenants |
| Sites per tenant | 2 (`SIM_SITE_1`, `SIM_SITE_2`) | 4–10 sites |
| Products per tenant | 20 SKUs across 4 categories (`CAT_BEV`, `CAT_DRY`, `CAT_FRESH`, `CAT_HOME`) | 100–500 SKUs |
| Time span | **730 days (2 full annual cycles)** (`2024-01-01` → `2025-12-31`) — required by **P02** | 730–1,095 days |
| Chronological splits | Train: `2024-01-01..2025-06-30` (18 months); Validation: `2025-07-01..2025-09-30` (3 months); Test (frozen): `2025-10-01..2025-12-31` (3 months) | Same strict chronological boundary |
| Approximate daily sales rows | `~58,400` rows (`2 × 2 × 20 × 730`) | `~500,000+` rows |

---

## 3. Table Specifications & Business Requirement Mapping

| Synthetic Table | Required Columns | Mapping | Generation Rules |
|---|---|---|---|
| `sim_sales_daily` | `dataset`, `tenant_id`, `site_id`, `product_id`, `business_date`, `quantity` (`each`), `is_simulated`, `available_at` | A01, A02, P01, P02 | Poisson/Negative-Binomial base demand + weekly pattern + annual seasonal wave + holiday/event multipliers + controlled zero-demand days (distinct from missing dates). |
| `sim_calendar_events` | `dataset`, `business_date`, `season_label`, `holiday_flag`, `holiday_name`, `commercial_event_flag`, `commercial_event_name`, `is_simulated`, `available_at` | A02, P01, P02 | Deterministic synthetic holiday calendar (fixed + floating synthetic holidays) and commercial promotions (`PROMO_SPRING`, `PROMO_BACK_TO_SCHOOL`, `PROMO_WINTER`) with `available_at` preceding `business_date`. |
| `sim_product_catalog` | `dataset`, `tenant_id`, `product_id`, `category_id`, `unit_acquisition_cost`, `sell_price`, `currency` (`MAD`), `product_priority_tier`, `is_simulated`, `available_at` | A01, A02, D01 | Enforces `0 < unit_acquisition_cost < sell_price`; explicitly separates acquisition cost from selling price. |
| `sim_inventory_daily` | `dataset`, `tenant_id`, `site_id`, `product_id`, `business_date`, `stock_on_hand` (`each`), `expected_receipts` (`each`), `is_simulated`, `available_at` | A01, D01 | Deterministic stock balance evolution with induced stock-out (`stock_on_hand = 0`) and overstock (`coverage_days > 20`) regimes across sites/periods. |
| `sim_supplier_constraints` | `dataset`, `tenant_id`, `site_id`, `product_id`, `supplier_id`, `lead_time_days` (`2..7`), `moq_units`, `safety_stock_days`, `is_simulated`, `available_at` | D01 | Integer MOQ ≥ 1, bounded lead times `2..7` days, explicit safety stock policy per tier. |
| `sim_budget_scenarios` | `dataset`, `tenant_id`, `site_id`, `scenario_id`, `budget_cap`, `currency` (`MAD`), `is_simulated` | D01 | Binding (`60%` of unconstrained need), moderate (`85%`), and unconstrained (`150%`) budget scenarios to test integer optimization under D01. |

---

## 4. Quality & Anti-Leakage Acceptance Criteria (Before Any Future Generator Activation)

1. Zero `NULL` primary keys; `quantity >= 0`; `unit_acquisition_cost > 0`; `sell_price > unit_acquisition_cost`; `is_simulated == true` on 100% of rows.
2. Two-tenant isolation test: identical `product_id` values present in `SIM_A` and `SIM_B` with distinct demand curves and costs; cross-tenant joins must yield 0 leaked rows.
3. Point-in-time test: perturbing future `sim_sales_daily`, `sim_product_catalog`, or `sim_calendar_events` after `origin_date` must leave all features at `<= origin_date` bit-for-bit unchanged.
4. No replacement of frozen STEP 07 fixtures: the existing STEP 07 frozen benchmark (`783` origins, `16,443` rows, 4 reference SHA-256 hashes) remains untouched and immutable.
