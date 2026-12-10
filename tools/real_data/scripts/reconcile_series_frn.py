"""FreshRetailNet-LT series reconciliation and hierarchy verification (DuckDB, read-only, host).

Usage: python -I reconcile_series_frn.py <dataset_root> <output_json>

Classifies every train store x product series by its observed lifecycle and decomposes the
missing daily observations of the full train grid. Eval is used for key/date presence only
(never sale_amount or any other target-derived value).
"""
import json, sys, time
from pathlib import Path
import duckdb

root = Path(sys.argv[1]).resolve()
out_path = Path(sys.argv[2]).resolve()
TRAIN = (root / "parquet/train/train.parquet").as_posix()
EVAL = (root / "parquet/eval/eval.parquet").as_posix()

con = duckdb.connect()
con.execute("SET memory_limit='4GB'; SET threads=4; SET preserve_insertion_order=false;")
# Only key, date and hierarchy columns are projected: no target is read from eval.
con.execute(f"""CREATE TEMP TABLE tr AS SELECT store_id, product_id, CAST(dt AS DATE) d,
  city_id, management_group_id, first_category_id, second_category_id, third_category_id
  FROM read_parquet('{TRAIN}')""")
con.execute(f"CREATE TEMP TABLE ev_keys AS SELECT DISTINCT store_id, product_id FROM read_parquet('{EVAL}')")
con.execute(f"CREATE TEMP TABLE ev_dates AS SELECT DISTINCT CAST(dt AS DATE) d FROM read_parquet('{EVAL}')")

R = {"script": "reconcile_series_frn.py", "timings_s": {}, "eval_columns_read": ["store_id", "product_id", "dt"]}

def q(name, sql, one=False):
    t = time.perf_counter()
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    R["timings_s"][name] = round(time.perf_counter() - t, 3)
    R[name] = rows[0] if one else rows
    return R[name]

g = q("train_window", """SELECT min(d) d_min, max(d) d_max, date_diff('day', min(d), max(d)) + 1 calendar_days,
  count(DISTINCT d) distinct_dates, count(*) n_rows FROM tr""", one=True)

con.execute("""CREATE TEMP TABLE cov AS
  SELECT t.store_id, t.product_id, count(*) n_days, min(d) d0, max(d) d1,
         date_diff('day', min(d), max(d)) + 1 span_days,
         (e.store_id IS NOT NULL) in_eval
  FROM tr t LEFT JOIN ev_keys e USING (store_id, product_id)
  GROUP BY t.store_id, t.product_id, e.store_id""")
con.execute(f"""CREATE TEMP TABLE cls AS SELECT *,
  d0 > DATE '{g['d_min']}' AS late_start,
  d1 < DATE '{g['d_max']}' AS early_end,
  n_days < span_days AS has_internal_gaps,
  date_diff('day', DATE '{g['d_min']}', d0) leading_missing,
  date_diff('day', d1, DATE '{g['d_max']}') trailing_missing,
  span_days - n_days internal_missing,
  CASE
    WHEN d0 = DATE '{g['d_min']}' AND d1 = DATE '{g['d_max']}' AND n_days = span_days THEN 'complete'
    WHEN d0 = DATE '{g['d_min']}' AND d1 = DATE '{g['d_max']}' THEN 'incomplete_full_span_with_gaps'
    WHEN d0 > DATE '{g['d_min']}' AND d1 = DATE '{g['d_max']}' THEN 'newly_introduced'
    WHEN d0 = DATE '{g['d_min']}' AND d1 < DATE '{g['d_max']}' THEN 'discontinued_or_suspended'
    ELSE 'introduced_then_discontinued_or_suspended'
  END AS lifecycle
  FROM cov""")

q("lifecycle_classes", """SELECT lifecycle, count(*) series,
  sum(CASE WHEN has_internal_gaps THEN 1 ELSE 0 END) series_with_internal_gaps,
  sum(CASE WHEN in_eval THEN 1 ELSE 0 END) series_present_in_eval,
  sum(n_days) observed_days, sum(internal_missing) internal_missing_days,
  sum(leading_missing) leading_missing_days, sum(trailing_missing) trailing_missing_days,
  min(n_days) min_days, median(n_days) median_days, max(n_days) max_days
  FROM cls GROUP BY lifecycle ORDER BY lifecycle""")

q("reconciliation", f"""SELECT count(*) series,
  count(*) * {g['calendar_days']} full_grid_cells,
  sum(n_days) observed_rows,
  count(*) * {g['calendar_days']} - sum(n_days) total_missing_grid_cells,
  sum(internal_missing) internal_missing_days,
  sum(leading_missing) leading_missing_days,
  sum(trailing_missing) trailing_missing_days,
  sum(CASE WHEN has_internal_gaps THEN 1 ELSE 0 END) series_with_internal_gaps,
  sum(CASE WHEN NOT has_internal_gaps THEN 1 ELSE 0 END) series_contiguous,
  sum(CASE WHEN n_days = {g['calendar_days']} THEN 1 ELSE 0 END) series_all_calendar_days,
  sum(CASE WHEN early_end AND in_eval THEN 1 ELSE 0 END) early_end_but_present_in_eval
  FROM cls""", one=True)

# Gap runs (consecutive missing days inside a series' own span)
con.execute("""CREATE TEMP TABLE gaps AS SELECT store_id, product_id,
  date_diff('day', prev_d, d) - 1 gap_len FROM (
    SELECT store_id, product_id, d, lag(d) OVER (PARTITION BY store_id, product_id ORDER BY d) prev_d FROM tr)
  WHERE prev_d IS NOT NULL AND date_diff('day', prev_d, d) > 1""")
q("gap_runs_summary", """SELECT count(*) gap_runs, sum(gap_len) missing_days_in_runs, min(gap_len) min_len,
  median(gap_len) median_len, quantile_cont(gap_len, 0.95) p95_len, max(gap_len) max_len FROM gaps""", one=True)
q("gap_run_length_buckets", """SELECT CASE WHEN gap_len = 1 THEN '1' WHEN gap_len <= 6 THEN '2-6'
  WHEN gap_len <= 27 THEN '7-27' WHEN gap_len <= 89 THEN '28-89' ELSE '90+' END bucket,
  count(*) runs, sum(gap_len) missing_days FROM gaps GROUP BY bucket ORDER BY min(gap_len)""")

# Dates on which an entire store has no row although it has rows before and after (store-wide absence)
q("store_wide_absent_dates", f"""WITH sd AS (SELECT store_id, min(d) s0, max(d) s1 FROM tr GROUP BY store_id),
  cal AS (SELECT unnest(generate_series(DATE '{g['d_min']}', DATE '{g['d_max']}', INTERVAL 1 DAY))::DATE d),
  present AS (SELECT DISTINCT store_id, d FROM tr)
  SELECT count(*) store_date_pairs_absent, count(DISTINCT sd.store_id) stores_affected
  FROM sd JOIN cal ON cal.d BETWEEN sd.s0 AND sd.s1
  LEFT JOIN present p ON p.store_id = sd.store_id AND p.d = cal.d WHERE p.store_id IS NULL""", one=True)
q("dates_absent_from_whole_dataset", f"""WITH cal AS (SELECT unnest(generate_series(DATE '{g['d_min']}', DATE '{g['d_max']}', INTERVAL 1 DAY))::DATE d)
  SELECT count(*) n FROM cal LEFT JOIN (SELECT DISTINCT d FROM tr) t USING (d) WHERE t.d IS NULL""", one=True)
q("eval_dates_contiguous_after_train", f"""SELECT min(d) e0, max(d) e1, count(*) n,
  date_diff('day', DATE '{g['d_max']}', min(d)) days_after_train_end FROM ev_dates""", one=True)

# Hierarchy verification
q("store_city_conflicts", "SELECT count(*) n FROM (SELECT store_id FROM tr GROUP BY store_id HAVING count(DISTINCT city_id) > 1)", one=True)
q("product_path_conflicts", """SELECT count(*) n FROM (SELECT product_id FROM tr GROUP BY product_id HAVING
  count(DISTINCT (management_group_id, first_category_id, second_category_id, third_category_id)) > 1)""", one=True)
q("n3_with_multiple_n2", """SELECT third_category_id, list(DISTINCT second_category_id ORDER BY second_category_id) n2_parents,
  list(DISTINCT first_category_id ORDER BY first_category_id) n1, list(DISTINCT management_group_id ORDER BY management_group_id) mgmt,
  count(DISTINCT product_id) products FROM tr GROUP BY third_category_id HAVING count(DISTINCT second_category_id) > 1""")
q("n2_with_multiple_n1", """SELECT second_category_id, list(DISTINCT first_category_id ORDER BY first_category_id) n1_parents
  FROM tr GROUP BY second_category_id HAVING count(DISTINCT first_category_id) > 1""")
q("n1_with_multiple_mgmt", """SELECT first_category_id, list(DISTINCT management_group_id ORDER BY management_group_id) mgmt_parents
  FROM tr GROUP BY first_category_id HAVING count(DISTINCT management_group_id) > 1""")
q("n3_161_products", """SELECT second_category_id, first_category_id, management_group_id,
  list(DISTINCT product_id ORDER BY product_id) products, count(DISTINCT product_id) n_products, count(*) rows
  FROM tr WHERE third_category_id = 161 GROUP BY ALL ORDER BY second_category_id""")

out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(R, indent=2, default=str), encoding="utf-8")
print(json.dumps({k: R[k] for k in ("train_window", "reconciliation", "lifecycle_classes", "n3_with_multiple_n2",
                                    "n2_with_multiple_n1", "n1_with_multiple_mgmt", "store_city_conflicts",
                                    "product_path_conflicts", "gap_runs_summary", "gap_run_length_buckets",
                                    "store_wide_absent_dates", "dates_absent_from_whole_dataset",
                                    "eval_dates_contiguous_after_train", "n3_161_products")}, indent=2, default=str))
