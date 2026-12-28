"""Business field origins for the two active dataset contracts."""

from pipelines.adapters import freshretailnet as frn


def _field(source, columns, unit, meaning, origin, transformation, limitation=None):
    return {"source": source, "source_fields": columns.split(), "unit": unit,
            "meaning": meaning, "origin": origin, "transformation": transformation,
            "limitation": limitation}


_FRN_SOURCE = {
    "city_id": ("id", "Encoded city"),
    "store_id": ("id", "Encoded store"),
    "management_group_id": ("id", "Management group"),
    "first_category_id": ("id", "First category level"),
    "second_category_id": ("id", "Second category level"),
    "third_category_id": ("id", "Third category level; use the complete category path"),
    "product_id": ("id", "Encoded product"),
    "dt": ("ISO date", "Business date"),
    "sale_amount": (frn.SALES_UNIT, "Daily normalized sales; physical conversion factor unavailable"),
    "hours_sale": (frn.SALES_UNIT, "24 hourly normalized sales observations"),
    "stock_hour6_22_cnt": ("hours", "Observed stockout hours in [06:00, 22:00)"),
    "hours_stock_status": ("binary", "24 hourly stockout annotations; 1 means stockout"),
    "activity_flag": ("binary", "Commercial activity"),
    "discount": ("ratio", "Relative price; absolute selling price unavailable"),
    "holiday_flag": ("binary", "Published non-working day flag"),
    "precpt": ("source scale", "Observed precipitation"),
    "avg_temperature": ("source scale", "Observed mean temperature"),
    "avg_humidity": ("source scale", "Observed mean humidity"),
    "avg_wind_level": ("source scale", "Observed mean wind level"),
}

_SYNTHETIC_FIELDS = {
    "sim_sites": [("id", "tenant_id site_id region_code calendar_region"), ("IANA zone", "timezone")],
    "sim_product_catalog": [
        ("id", "tenant_id product_id category_id supplier_id"), ("unit code", "unit"),
        ("MAD/each", "unit_acquisition_cost sell_price"), ("currency code", "currency"),
        ("tier", "product_priority_tier"), ("ISO date", "launch_date"),
    ],
    "sim_calendar_events": [
        ("ISO date", "business_date event_start_date event_end_date"), ("ordinal", "day_of_week month quarter"),
        ("binary", "holiday_flag commercial_event_flag"),
        ("label", "season_label holiday_name commercial_event_name event_type region_code calendar_source_type"),
    ],
    "sim_sales_daily": [
        ("id", "tenant_id site_id product_id"), ("ISO date", "business_date"), ("each", "units_sold"),
        ("unit code", "unit"), ("binary", "is_missing_observation stockout_censored"),
    ],
    "sim_inventory_daily": [
        ("id", "tenant_id site_id product_id"), ("ISO date", "business_date"),
        ("each", "opening_inventory incoming_receipts stock_adjustments fulfilled_sales closing_inventory expected_receipts safety_stock_units"),
        ("days", "coverage_days"), ("binary", "is_stockout is_overstock"),
    ],
    "sim_supplier_constraints": [
        ("id", "tenant_id site_id product_id supplier_id"), ("MAD/each", "unit_acquisition_cost"),
        ("days", "lead_time_days safety_stock_days"), ("each", "moq_units order_multiple"),
        ("tier", "product_priority_tier"), ("currency code", "currency"),
    ],
    "sim_budget_scenarios": [
        ("id", "tenant_id site_id scenario_id"), ("label", "scenario_regime approval_status"),
        ("MAD", "budget_cap"), ("currency code", "currency"),
    ],
}

_SIMULATOR_TRANSFORMATIONS = {
    "units_sold": "Fulfilled demand, blank when the observation is missing",
    "closing_inventory": "Opening inventory + receipts + adjustments − fulfilled sales",
    "coverage_days": "Closing inventory divided by the baseline daily demand rate (blank/NULL when expected daily demand is zero)",
    "is_stockout": "Closing inventory is zero or demand could not be fulfilled",
    "is_overstock": "Coverage exceeds the profile overstock threshold",
    "unit_acquisition_cost": "Seeded per-tenant and per-product cost, rounded to cents",
    "sell_price": "Simulated acquisition cost multiplied by the configured margin factor, rounded to cents",
    "lead_time_days": "Deterministic supplier delay from 2 to 7 days",
    "expected_receipts": "Units in the simulated pending-receipt schedule",
}


def synthetic_source_fields(table: str) -> dict:
    groups = (*_SYNTHETIC_FIELDS[table], ("id", "dataset"), ("binary", "is_simulated"), ("UTC instant", "available_at"))
    return {
        field: _field(f"simulator:{table}.csv", field, unit, field.replace("_", " "), "simulated",
                      _SIMULATOR_TRANSFORMATIONS.get(field, "Generated fixture value retained from CSV"),
                      "Blank source values remain missing; values describe synthetic operations only")
        for unit, names in groups for field in names.split()
    }


def business_field_provenance(identity: str) -> dict:
    if identity == "synthetic_demo":
        return {
            "source_tables": {name: synthetic_source_fields(name) for name in _SYNTHETIC_FIELDS},
            "derived_fields": {
                "availability_rate": _field("inventory_period_metrics", "stockout_days total_days", "ratio",
                                            "Availability over inventory days", "derived",
                                            "1 − stockout days / inventory days",
                                            "Inventory days and missing sales days describe different observations"),
                "inventory_turnover": _field("inventory_period_metrics", "units_sold_total avg_inventory_units",
                                              "turns per period", "Stock rotation", "derived",
                                              "Observed sales units / mean closing inventory units",
                                              "Unavailable without observed sales or a positive denominator"),
                "avg_inventory_value_at_cost": _field("inventory_daily_metrics",
                                                       "closing_inventory unit_acquisition_cost", "MAD",
                                                       "Mean inventory value at cost", "derived",
                                                       "Average of closing stock × acquisition cost"),
                "avg_coverage_days": _field("sim_inventory_daily.csv", "coverage_days", "days",
                                            "Mean of available daily coverage estimates", "derived",
                                            "Mean by site, product and period",
                                            "Coverage is a synthetic estimate"),
                "cumulative_stockout_days": _field("inventory_daily_metrics",
                                                   "is_stockout is_missing_observation business_date", "days",
                                                   "Total duration of observed stockout episodes", "derived",
                                                   "Count consecutive observed stockout days; gaps break episodes"),
            },
            "operational_fields": {
                "reserved_units": _field("STOKORA decision scenario", "products.reserved_units", "each",
                                         "Stock reserved for existing obligations", "simulated",
                                         "Subtract from available inventory plus expected receipts",
                                         "Scenario input; no observed reserves supplied"),
            },
        }
    if identity != frn.DATASET_IDENTITY:
        return {}
    source = f"{frn.REPO_ID}@{frn.PINNED_REVISION}"
    if set(_FRN_SOURCE) != set(frn.SOURCE_COLUMNS):
        raise ValueError("FreshRetailNet field provenance differs from the pinned source schema")
    fields = {name: _field(source, name, unit, meaning, "observed", "Retained verbatim in Bronze")
              for name, (unit, meaning) in _FRN_SOURCE.items()}
    return {
        "source_tables": {"FreshRetailNet-LT": fields},
        "derived_fields": {
            "business_date": _field(source, "dt", "ISO date", "Business date", "derived", "Parse ISO date"),
            "year_month": _field(source, "dt", "ISO month", "Business month", "derived", "Format parsed date as YYYY-MM"),
            "stockout_hours_business": _field(source, "hours_stock_status", "hours", "Business-window stockout",
                                             "derived", "Count ones at hour indices 6 through 21",
                                             "Stockout annotations do not measure inventory quantities"),
            "stockout_hours_24h": _field(source, "hours_stock_status", "hours", "Whole-day stockout",
                                        "derived", "Count ones over all 24 hours"),
            "availability_rate_business": _field(source, "hours_stock_status", "ratio", "Observed availability",
                                                "derived", "1 − stockout hours between 06:00 and 22:00 / 16"),
            "censoring_class": _field(source, "hours_stock_status", "category", "Censoring of observed sales",
                                      "derived", "No, partial or full stockout in the 16-hour business window"),
            "sales_state": _field(source, "sale_amount hours_stock_status", "category", "Observed sale state",
                                  "derived", "Classify positive or zero sales by presence of business-window stockout",
                                  "An absent date does not represent zero sales"),
            "discount_rate_off": _field(source, "discount", "ratio", "Fraction off the reference price",
                                        "derived", "Round 1 − ratio to ten decimal places"),
            "is_discounted": _field(source, "discount", "binary", "Discount is present", "derived", "Ratio below 1"),
            **{
                name: _field(source, original, _FRN_SOURCE[original][0], _FRN_SOURCE[original][1],
                             "observed", "Rename unchanged in Silver")
                for name, original in {
                    "sales_normalized": "sale_amount", "hourly_sales_normalized": "hours_sale",
                    "hourly_stockout_flag": "hours_stock_status", "discount_ratio": "discount",
                    "non_working_day_flag": "holiday_flag",
                }.items()
            },
        },
        "unavailable_fields": [
            "physical_inventory", "unit_acquisition_cost", "sell_price", "inventory_value_at_cost",
            "inventory_turnover", "coverage_days", "supplier", "lead_time_days", "reserved_units", "receipts",
        ],
    }
