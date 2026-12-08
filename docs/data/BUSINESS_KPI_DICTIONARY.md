# STOKORA — Business KPI Dictionary & Analytical Access Contract (`business-kpi-v1.0`)

**Implementation:** `pipelines/silver/business.py`, `pipelines/gold/business_marts.py`
**Authoritative Requirements:** [BUSINESS_REQUIREMENTS.md](../requirements/BUSINESS_REQUIREMENTS.md) · [contracts/business_kpis.md](../../contracts/business_kpis.md)

---

## 1. A01 — Inventory Business Intelligence Marts

**Approved Requirement (verbatim):**
> Quels sont les produits les plus touchés par les ruptures de stock et les surstocks, en fonction des sites et des périodes ?

| Mart | Grain | Key KPI Formulas & Conventions |
|---|---|---|
| `inventory_daily_metrics` | `(dataset, tenant_id, site_id, product_id, business_date)` | `units_sold` (`NULL` if `is_missing_observation=true`, never coerced to 0); `is_zero_closing_inventory = (closing_inventory == 0)`; `inventory_value_at_cost = closing_inventory * unit_acquisition_cost` (strictly `unit_acquisition_cost`, NEVER `sell_price`). Daily granularity only — no inferred intraday stockout hours. |
| `inventory_period_metrics` | `(dataset, tenant_id, site_id, product_id, category_id, period_month)` | `completeness_rate = observed_days / total_days`; `stockout_rate = stockout_days / total_days`; `overstock_rate = overstock_days / total_days`; `availability_rate = 1 - stockout_rate`; `inventory_turnover = units_sold_total / avg_inventory_units` (`NULL` + `kpi_status="unavailable_zero_denominator"` if `avg_inventory_units == 0`); `immobilized_value_overstock = avg(inventory_value_at_cost when is_overstock else 0)`. |
| `stock_risk_product_site` | `(dataset, tenant_id, site_id, product_id)` | Dense rankings `stockout_rank` (by `stockout_rate DESC, stockout_days DESC`) and `overstock_rank` (by `overstock_rate DESC, immobilized_value_overstock DESC`) per `(dataset, tenant_id, site_id)`. |

---

## 2. A02 — Seasonal & Commercial-Event Sales Intelligence Marts

**Approved Requirement (verbatim):**
> Comment évoluent les ventes en fonction des saisons, des jours fériés et des événements commerciaux ?

| Mart | Grain | Key KPI Formulas & Conventions |
|---|---|---|
| `sales_seasonal_metrics` | `(dataset, tenant_id, site_id, product_id, category_id, year, season_label)` | Computed strictly over observed days (`~is_missing_observation`, retaining valid 0 sales). `revenue_total = SUM(units_sold * sell_price)`; `seasonal_demand_index = avg_daily_units / sku_overall_avg_daily_units` (`NULL` if 0); `yoy_growth_pct = (avg_daily_units - prev_year_same_season) / prev_year_same_season` (`NULL` if no prior year or 0 denominator). `calendar_source_type = "simulated"`. |
| `sales_event_metrics` | `(dataset, tenant_id, site_id, category_id, event_type, event_name)` | Mutually exclusive `event_type` (`regular`, `holiday`, `commercial_event`, `holiday_and_promo`) prevents double-counting when holidays and promotions overlap. `comparable_uplift_pct = (avg_daily_units - regular_avg_daily_units) / regular_avg_daily_units`. Every row carries `association_label = "association observée"` (non-causal). |
| `product_seasonal_rankings` | `(dataset, tenant_id, season_label, product_id)` | `seasonal_rank` per `(dataset, tenant_id, season_label)` ordered by `avg_daily_units DESC`. |

---

## 3. Authorized Analytical Access Contract (`business_view`)

All reads MUST go through `business_view(spark, gold_root, mart, snapshot_id, principal=..., grants=..., tenant=..., dataset=..., filters=...)`:
- Enforces `mart in BUSINESS_MARTS` and `tenant in grants[principal]` (raises `PermissionError` otherwise).
- Enforces the atomic publication barrier (`business_snapshot_manifest.status == "committed"`); uncommitted or unknown snapshots return `0` rows.
- Parameterized filter allowlist: `site_id`, `product_id`, `category_id`, `date_from`, `date_to`, `season_label`, `commercial_event_name`, `event_type`, `period_month`.

### Example Queries (Authorized Python/Spark API)
```python
# A01: Top 5 stockout-impacted products for SIM_A at SIM_SITE_1
top_stockouts = (
    business_view(spark, gold_root, "stock_risk_product_site", snap,
                  principal="analyst_a", grants={"analyst_a": ("SIM_A",)},
                  tenant="SIM_A", filters={"site_id": "SIM_SITE_1"})
    .orderBy("stockout_rank").limit(5)
)

# A02: Commercial-event vs regular-day sales association for SIM_A CAT_HOME
event_uplift = business_view(
    spark, gold_root, "sales_event_metrics", snap,
    principal="analyst_a", grants={"analyst_a": ("SIM_A",)},
    tenant="SIM_A", filters={"category_id": "CAT_HOME"},
)
```
