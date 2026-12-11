/** FreshRetailNet-LT real-data API types (server snapshot served by /api/v1/frn/*). Units: normalized sales index. */

export interface FrnTable<Row extends unknown[] = Array<string | number | null>> {
  columns: string[];
  rows: Row[];
}

export interface FrnMeta {
  dataset_identity: "freshretailnet_lt";
  is_simulated: false;
  workload: string;
  source_revision: string;
  sales_unit: string;
  unit_label_fr: string | null;
  attribution: string;
  snapshot_sha256: string;
  generated_at_utc: string | null;
  notes_fr: string[];
  authority: "server";
}

export interface FrnOverview extends FrnMeta {
  observed: {
    series: number;
    observations: number;
    window: [string, string];
    sales_states: Record<string, number>;
    censoring_classes: Record<string, number>;
    silver_sales_normalized_total: number;
    silver_stockout_days: number;
  };
  completeness: Record<string, number>;
  lifecycle: Record<string, number>;
  monthly_stockout: FrnTable;
  city_stockout: FrnTable;
  category_stockout: FrnTable;
}

export interface FrnDaily extends FrnMeta {
  filter: { first_category_id: number | null; city_id: number | null };
  columns: string[];
  rows: Array<[string, number, number]>;
  missing_dates_are_not_zero: true;
}

export interface FrnRankings extends FrnMeta {
  top_stores: FrnTable;
  top_products: FrnTable;
  category_paths: FrnTable;
  shared_level3_paths: FrnTable;
  demand_patterns: FrnTable;
}

export interface FrnMetric {
  n: number;
  mae: number | null;
  rmse: number | null;
  bias: number | null;
  wape: number | null;
  mase?: number | null;
  mase_invalid_denominator?: number;
}

export interface FrnForecasts extends FrnMeta {
  forecasts: {
    status: string;
    method: string;
    best_baseline_fold_a: string;
    ml_beats_best_baseline_on_both_folds: Record<string, boolean>;
    selection_metric: string;
    contract: { horizon_days: number; lookback_days: number; validation_cutoffs: string[]; locked_test: [string, string] };
    folds: Record<string, { validation_cutoff: string; validation_series: number; validation_rows?: number;
      eligibility_at_h1?: Record<string, number>; train_rows_uncensored_labels?: number; overall: Record<string, FrnMetric>;
      uncensored_targets: Record<string, FrnMetric>; by_lifecycle: Record<string, Record<string, FrnMetric>> }>;
    mlflow_experiment: string | null;
    latest_by_date: FrnTable;
    validation_fold_b_by_date: FrnTable;
  };
}

/** Server capability catalogue entry (GET /api/v1/datasets/capabilities): pipeline states are authoritative. */
export interface DatasetCatalogueEntry {
  identity: string;
  selectable: boolean;
  lifecycle: string;
  pipeline_states?: Record<string, string>;
}

export interface DatasetCatalogue {
  authority: "server";
  datasets: DatasetCatalogueEntry[];
}
