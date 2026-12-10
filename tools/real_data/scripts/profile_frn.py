"""FreshRetailNet-LT host profiling (DuckDB, out-of-core; no pandas collection of the dataset).

Usage: python -I profile_frn.py <dataset_root> <output_json>
Every number written here is computed from the local Parquet files; nothing is copied from the card.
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
con.execute(f"CREATE VIEW tr AS SELECT 'train' AS split, * FROM read_parquet('{TRAIN}')")
con.execute(f"CREATE VIEW ev AS SELECT 'eval' AS split, * FROM read_parquet('{EVAL}')")
con.execute("CREATE VIEW allr AS SELECT * FROM tr UNION ALL SELECT * FROM ev")

R = {"timings_s": {}}

def q(name, sql, one=False):
    t = time.perf_counter()
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    R["timings_s"][name] = round(time.perf_counter() - t, 3)
    R[name] = rows[0] if one else rows
    return R[name]

for s in ("tr", "ev"):
    q(f"cardinality_{s}", f"""
      SELECT count(*) n_rows, count(DISTINCT city_id) cities, count(DISTINCT store_id) stores,
        count(DISTINCT product_id) products, count(DISTINCT management_group_id) mgmt_groups,
        count(DISTINCT first_category_id) cat1, count(DISTINCT second_category_id) cat2,
        count(DISTINCT third_category_id) cat3,
        count(DISTINCT (store_id, product_id)) series,
        min(dt) min_dt, max(dt) max_dt, count(DISTINCT dt) distinct_dates,
        sum(CASE WHEN try_strptime(dt, '%Y-%m-%d') IS NULL THEN 1 ELSE 0 END) invalid_dt
      FROM {s}""", one=True)

q("cardinality_union", """
  SELECT count(DISTINCT city_id) cities, count(DISTINCT store_id) stores, count(DISTINCT product_id) products,
    count(DISTINCT (store_id, product_id)) series, min(dt) min_dt, max(dt) max_dt FROM allr""", one=True)

# Nulls per column (both splits)
cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{TRAIN}')").fetchall()]
R["columns"] = [dict(name=r[0], type=r[1]) for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{TRAIN}')").fetchall()]
null_sql = ", ".join(f"sum(CASE WHEN {c} IS NULL THEN 1 ELSE 0 END) AS {c}" for c in cols)
q("nulls_train", f"SELECT {null_sql} FROM tr", one=True)
q("nulls_eval", f"SELECT {null_sql} FROM ev", one=True)

# Duplicates within split and train/eval key overlap
for s in ("tr", "ev"):
    q(f"duplicate_keys_{s}", f"""SELECT count(*) dup_key_groups, coalesce(sum(c),0) rows_in_dup_groups
      FROM (SELECT store_id, product_id, dt, count(*) c FROM {s} GROUP BY ALL HAVING count(*)>1)""", one=True)
    q(f"exact_duplicate_rows_{s}", f"SELECT count(*) - (SELECT count(*) FROM (SELECT DISTINCT * EXCLUDE (split) FROM {s})) AS exact_dup_rows FROM {s}", one=True)
q("train_eval_key_overlap", """SELECT count(*) overlapping_keys FROM
  (SELECT DISTINCT store_id, product_id, dt FROM ev) e JOIN (SELECT DISTINCT store_id, product_id, dt FROM tr) t USING (store_id, product_id, dt)""", one=True)
q("eval_series_relation", """
  WITH es AS (SELECT DISTINCT store_id, product_id FROM ev), ts AS (SELECT DISTINCT store_id, product_id FROM tr)
  SELECT (SELECT count(*) FROM es) eval_series, (SELECT count(*) FROM es JOIN ts USING (store_id, product_id)) eval_series_in_train,
         (SELECT count(*) FROM ts) train_series""", one=True)
q("eval_dates", "SELECT dt, count(*) n FROM ev GROUP BY dt ORDER BY dt")
q("train_rows_per_date_summary", """SELECT min(n) min_rows_per_date, max(n) max_rows_per_date, avg(n) avg_rows_per_date
  FROM (SELECT dt, count(*) n FROM tr GROUP BY dt)""", one=True)

# Series coverage (train)
con.execute("""CREATE TEMP TABLE cov AS SELECT store_id, product_id, count(*) n_days, min(CAST(dt AS DATE)) d0, max(CAST(dt AS DATE)) d1,
  date_diff('day', min(CAST(dt AS DATE)), max(CAST(dt AS DATE))) + 1 span_days FROM tr GROUP BY ALL""")
q("series_coverage_train", """SELECT count(*) series, min(n_days) min_days, quantile_cont(n_days,0.05) p05_days,
  median(n_days) median_days, quantile_cont(n_days,0.95) p95_days, max(n_days) max_days,
  sum(CASE WHEN n_days < span_days THEN 1 ELSE 0 END) series_with_internal_gaps,
  sum(span_days - n_days) total_internal_missing_days,
  count(DISTINCT d0) distinct_start_dates, count(DISTINCT d1) distinct_end_dates FROM cov""", one=True)
q("series_n_days_histogram", "SELECT n_days, count(*) series FROM cov GROUP BY n_days ORDER BY n_days")
q("series_start_dates", "SELECT d0, count(*) series FROM cov GROUP BY d0 ORDER BY series DESC LIMIT 10")
q("series_end_dates", "SELECT d1, count(*) series FROM cov GROUP BY d1 ORDER BY series DESC LIMIT 10")

# Hourly arrays
for s in ("tr", "ev"):
    q(f"hourly_lengths_{s}", f"""SELECT len(hours_sale) len_sale, len(hours_stock_status) len_status, count(*) n FROM {s} GROUP BY ALL ORDER BY n DESC""")
    q(f"hourly_status_domain_{s}", f"""SELECT v, count(*) n FROM (SELECT unnest(hours_stock_status) v FROM {s}) GROUP BY v ORDER BY v""")
    q(f"hourly_sale_domain_{s}", f"""SELECT min(v) min_v, max(v) max_v, sum(CASE WHEN v<0 THEN 1 ELSE 0 END) negative_hours,
        sum(CASE WHEN v IS NULL THEN 1 ELSE 0 END) null_hours, count(*) n_hours FROM (SELECT unnest(hours_sale) v FROM {s})""", one=True)

# Stockout-count reconciliation hypotheses (1-based semantics tested empirically)
con.execute("""CREATE TEMP MACRO cnt_win(arr, val, lo, hi) AS
  len(list_filter(list_slice(arr, lo + 1, hi + 1), lambda x: x = val))""")
for s in ("tr", "ev"):
    q(f"stockout_reconciliation_{s}", f"""SELECT count(*) n,
      sum(CASE WHEN stock_hour6_22_cnt = cnt_win(hours_stock_status, 1, 6, 21) THEN 1 ELSE 0 END) eq_ones_h6_21,
      sum(CASE WHEN stock_hour6_22_cnt = cnt_win(hours_stock_status, 1, 6, 22) THEN 1 ELSE 0 END) eq_ones_h6_22,
      sum(CASE WHEN stock_hour6_22_cnt = cnt_win(hours_stock_status, 0, 6, 21) THEN 1 ELSE 0 END) eq_zeros_h6_21,
      sum(CASE WHEN stock_hour6_22_cnt = cnt_win(hours_stock_status, 0, 6, 22) THEN 1 ELSE 0 END) eq_zeros_h6_22,
      sum(CASE WHEN stock_hour6_22_cnt = cnt_win(hours_stock_status, 1, 0, 23) THEN 1 ELSE 0 END) eq_ones_all24,
      min(stock_hour6_22_cnt) min_cnt, max(stock_hour6_22_cnt) max_cnt FROM {s}""", one=True)
q("stock_cnt_histogram_train", "SELECT stock_hour6_22_cnt, count(*) n FROM tr GROUP BY ALL ORDER BY 1")

# Sales semantic checks: is status=1 associated with zero hourly sales? (polarity evidence)
q("hourly_sales_by_status_train", """SELECT st, count(*) AS n_hours, avg(v) mean_sale, sum(CASE WHEN v=0 THEN 1 ELSE 0 END)::DOUBLE/count(*) share_zero
  FROM (SELECT unnest(hours_stock_status) st, unnest(hours_sale) v FROM tr) GROUP BY st ORDER BY st""")
q("status_by_hour_train", """SELECT h-1 AS hour, avg(st) mean_status, count(*) n FROM
  (SELECT unnest(hours_stock_status) st, generate_subscripts(hours_stock_status, 1) h FROM tr) GROUP BY h ORDER BY h""")
q("sales_by_hour_train", """SELECT h-1 AS hour, avg(v) mean_sale FROM
  (SELECT unnest(hours_sale) v, generate_subscripts(hours_sale, 1) h FROM tr) GROUP BY h ORDER BY h""")

# Daily vs hourly sales reconciliation
for s in ("tr", "ev"):
    q(f"daily_hourly_reconciliation_{s}", f"""SELECT count(*) n,
      sum(CASE WHEN abs(sale_amount - list_sum(hours_sale)) <= 1e-6 THEN 1 ELSE 0 END) eq_1e6,
      sum(CASE WHEN abs(sale_amount - list_sum(hours_sale)) <= 1e-3 THEN 1 ELSE 0 END) eq_1e3,
      sum(CASE WHEN abs(sale_amount - list_sum(hours_sale)) <= 1e-2 THEN 1 ELSE 0 END) eq_1e2,
      max(abs(sale_amount - list_sum(hours_sale))) max_abs_diff,
      quantile_cont(abs(sale_amount - list_sum(hours_sale)), 0.99) p99_abs_diff FROM {s}""", one=True)

# Value domains
q("value_domains_train", """SELECT min(sale_amount) min_sale, max(sale_amount) max_sale, avg(sale_amount) mean_sale,
  sum(CASE WHEN sale_amount<0 THEN 1 ELSE 0 END) neg_sale, sum(CASE WHEN sale_amount=0 THEN 1 ELSE 0 END) zero_sale_days,
  min(discount) min_disc, max(discount) max_disc, sum(CASE WHEN discount>1 THEN 1 ELSE 0 END) disc_gt_1,
  sum(CASE WHEN discount<=0 THEN 1 ELSE 0 END) disc_le_0, sum(CASE WHEN discount<1 THEN 1 ELSE 0 END) discounted_days,
  min(precpt) min_precpt, max(precpt) max_precpt, sum(CASE WHEN precpt<0 THEN 1 ELSE 0 END) neg_precpt,
  min(avg_temperature) min_temp, max(avg_temperature) max_temp,
  min(avg_humidity) min_hum, max(avg_humidity) max_hum, sum(CASE WHEN avg_humidity<0 OR avg_humidity>100 THEN 1 ELSE 0 END) hum_out_0_100,
  min(avg_wind_level) min_wind, max(avg_wind_level) max_wind FROM tr""", one=True)
q("flag_domains_train", """SELECT 'activity_flag' f, activity_flag v, count(*) n FROM tr GROUP BY ALL
  UNION ALL SELECT 'holiday_flag', holiday_flag, count(*) FROM tr GROUP BY ALL ORDER BY 1,2""")
q("discount_vs_activity_train", """SELECT activity_flag, discount<1 AS discounted, count(*) n FROM tr GROUP BY ALL ORDER BY 1,2""")
q("discount_histogram_train", """SELECT round(discount, 2) d, count(*) n FROM tr GROUP BY 1 ORDER BY n DESC LIMIT 15""")

# Zero sales vs stock status (zero sales are NOT automatic stockouts)
q("zero_sales_vs_stockout_train", """SELECT sale_amount=0 AS zero_sale, stock_hour6_22_cnt>0 AS any_stockout_6_22, count(*) n
  FROM tr GROUP BY ALL ORDER BY 1,2""")

# Hierarchy and store-city consistency
q("hierarchy_consistency", """SELECT
  (SELECT count(*) FROM (SELECT store_id FROM allr GROUP BY store_id HAVING count(DISTINCT city_id)>1)) stores_multi_city,
  (SELECT count(*) FROM (SELECT product_id FROM allr GROUP BY product_id HAVING count(DISTINCT (management_group_id, first_category_id, second_category_id, third_category_id))>1)) products_multi_hierarchy,
  (SELECT count(*) FROM (SELECT third_category_id FROM allr GROUP BY 1 HAVING count(DISTINCT second_category_id)>1)) cat3_multi_parent,
  (SELECT count(*) FROM (SELECT second_category_id FROM allr GROUP BY 1 HAVING count(DISTINCT first_category_id)>1)) cat2_multi_parent,
  (SELECT count(*) FROM (SELECT first_category_id FROM allr GROUP BY 1 HAVING count(DISTINCT management_group_id)>1)) cat1_multi_parent""", one=True)
q("weather_per_city_day_consistency", """SELECT count(*) city_days, sum(CASE WHEN nv>1 THEN 1 ELSE 0 END) city_days_multi_weather FROM
  (SELECT city_id, dt, count(DISTINCT (precpt, avg_temperature, avg_humidity, avg_wind_level)) nv FROM tr GROUP BY ALL)""", one=True)
q("holiday_per_date_consistency", """SELECT count(*) dates, sum(CASE WHEN nv>1 THEN 1 ELSE 0 END) dates_multi_holiday FROM
  (SELECT dt, count(DISTINCT holiday_flag) nv FROM tr GROUP BY ALL)""", one=True)
q("holiday_dates_train", "SELECT dt FROM tr WHERE holiday_flag=1 GROUP BY dt ORDER BY dt")
q("stores_per_city", "SELECT city_id, count(DISTINCT store_id) stores FROM allr GROUP BY 1 ORDER BY 1")

# Stockout exposure summary
q("stockout_exposure_train", """SELECT avg(stock_hour6_22_cnt)/16.0 AS mean_share_hours_out_6_22,
  sum(CASE WHEN stock_hour6_22_cnt>0 THEN 1 ELSE 0 END)::DOUBLE/count(*) share_days_any_stockout_6_22,
  sum(CASE WHEN stock_hour6_22_cnt>=16 THEN 1 ELSE 0 END)::DOUBLE/count(*) share_days_fully_out_6_22,
  sum(stock_hour6_22_cnt) total_out_hours_6_22, count(*)*16 total_hours_6_22 FROM tr""", one=True)

out_path.write_text(json.dumps(R, indent=2, default=str), encoding="utf-8")
print(json.dumps(R["timings_s"], indent=1))
