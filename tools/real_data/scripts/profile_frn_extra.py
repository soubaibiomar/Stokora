"""Second profiling pass: weather grain, annual coverage, eval structure, holiday/weekday pattern."""
import json, sys
from pathlib import Path
import duckdb
root = Path(sys.argv[1]).resolve(); out = Path(sys.argv[2]).resolve()
T = (root/"parquet/train/train.parquet").as_posix(); E = (root/"parquet/eval/eval.parquet").as_posix()
con = duckdb.connect(); con.execute("SET memory_limit='4GB'; SET threads=4")
con.execute(f"CREATE VIEW tr AS SELECT * FROM read_parquet('{T}')"); con.execute(f"CREATE VIEW ev AS SELECT * FROM read_parquet('{E}')")
R = {}
def q(k, sql, one=False):
    cur = con.execute(sql); cols=[d[0] for d in cur.description]; rows=[dict(zip(cols,r)) for r in cur.fetchall()]
    R[k] = rows[0] if one else rows
q("weather_per_store_day", """SELECT count(*) store_days, sum(CASE WHEN nv>1 THEN 1 ELSE 0 END) multi FROM
  (SELECT store_id, dt, count(DISTINCT (precpt, avg_temperature, avg_humidity, avg_wind_level)) nv FROM tr GROUP BY ALL)""", True)
q("activity_per_store_day", """SELECT count(*) store_days, sum(CASE WHEN nv>1 THEN 1 ELSE 0 END) multi FROM
  (SELECT store_id, dt, count(DISTINCT activity_flag) nv FROM tr GROUP BY ALL)""", True)
q("holiday_by_weekday", """SELECT dayofweek(CAST(dt AS DATE)) dow, holiday_flag, count(DISTINCT dt) dates FROM tr GROUP BY ALL ORDER BY 1,2""")
q("weekend_not_holiday_dates", """SELECT DISTINCT dt FROM tr WHERE dayofweek(CAST(dt AS DATE)) IN (0,6) AND holiday_flag=0 ORDER BY dt""")
q("weekday_holiday_dates", """SELECT DISTINCT dt FROM tr WHERE dayofweek(CAST(dt AS DATE)) BETWEEN 1 AND 5 AND holiday_flag=1 ORDER BY dt""")
con.execute("""CREATE TEMP TABLE cov AS SELECT store_id, product_id, count(*) n_days, min(CAST(dt AS DATE)) d0, max(CAST(dt AS DATE)) d1,
  date_diff('day', min(CAST(dt AS DATE)), max(CAST(dt AS DATE)))+1 span FROM tr GROUP BY ALL""")
q("annual_coverage", """SELECT sum(CASE WHEN span>=365 THEN 1 ELSE 0 END) span_ge_1y, sum(CASE WHEN span>=730 THEN 1 ELSE 0 END) span_ge_2y,
  sum(CASE WHEN n_days>=365 THEN 1 ELSE 0 END) obs_ge_365, sum(CASE WHEN n_days>=730 THEN 1 ELSE 0 END) obs_ge_730,
  sum(CASE WHEN n_days=770 THEN 1 ELSE 0 END) complete_770, sum(CASE WHEN n_days>=56 THEN 1 ELSE 0 END) obs_ge_56 FROM cov""", True)
q("coverage_buckets", """SELECT CASE WHEN n_days<60 THEN 'a <60' WHEN n_days<120 THEN 'b 60-119' WHEN n_days<240 THEN 'c 120-239'
  WHEN n_days<365 THEN 'd 240-364' WHEN n_days<730 THEN 'e 365-729' WHEN n_days<770 THEN 'f 730-769' ELSE 'g 770 (complete)' END bucket,
  count(*) series, sum(n_days) rows FROM cov GROUP BY 1 ORDER BY 1""")
q("gap_structure", """SELECT sum(CASE WHEN span>n_days THEN 1 ELSE 0 END) gapped_series, max(span-n_days) max_missing_in_series,
  median(CASE WHEN span>n_days THEN (span-n_days)::DOUBLE/span END) median_missing_ratio_gapped FROM cov""", True)
q("eval_series_train_end", """WITH es AS (SELECT DISTINCT store_id, product_id FROM ev)
  SELECT count(*) eval_series, sum(CASE WHEN c.d1=DATE '2025-07-13' THEN 1 ELSE 0 END) end_at_train_end,
    min(c.n_days) min_hist, median(c.n_days) med_hist, sum(CASE WHEN c.n_days=770 THEN 1 ELSE 0 END) complete_hist,
    sum(CASE WHEN c.span>=730 THEN 1 ELSE 0 END) span_ge_2y,
    sum(CASE WHEN c.d0<=DATE '2025-05-31' AND c.span>=44 THEN 1 ELSE 0 END) ge_44d FROM es JOIN cov c USING (store_id, product_id)""", True)
q("eval_last_42_days_complete", """WITH es AS (SELECT DISTINCT store_id, product_id FROM ev),
  w AS (SELECT store_id, product_id, count(*) n FROM tr WHERE dt >= '2025-06-02' GROUP BY ALL)
  SELECT count(*) series, sum(CASE WHEN coalesce(w.n,0)=42 THEN 1 ELSE 0 END) full_42 FROM es LEFT JOIN w USING (store_id, product_id)""", True)
q("eval_stockout", """SELECT avg(stock_hour6_22_cnt)/16.0 share_out_hours, sum(CASE WHEN stock_hour6_22_cnt=0 THEN 1 ELSE 0 END) uncensored_rows,
  sum(CASE WHEN stock_hour6_22_cnt>0 THEN 1 ELSE 0 END) censored_rows FROM ev""", True)
q("sale_positive_during_stockout_hours", """SELECT sum(CASE WHEN st=1 AND v>0 THEN 1 ELSE 0 END) pos_sale_out_hours,
  sum(CASE WHEN st=1 THEN 1 ELSE 0 END) out_hours FROM (SELECT unnest(hours_stock_status) st, unnest(hours_sale) v FROM tr)""", True)
q("full_day_out_with_sales", """SELECT sum(CASE WHEN stock_hour6_22_cnt=16 AND sale_amount>0 THEN 1 ELSE 0 END) n,
  sum(CASE WHEN stock_hour6_22_cnt=16 THEN 1 ELSE 0 END) full_out FROM tr""", True)
q("cat3_multi_parent_detail", """SELECT third_category_id, list(DISTINCT second_category_id) parents, count(DISTINCT product_id) products
  FROM tr GROUP BY 1 HAVING count(DISTINCT second_category_id)>1""")
q("monthly_rows", """SELECT strftime(CAST(dt AS DATE), '%Y-%m') ym, count(*) n, count(DISTINCT (store_id,product_id)) series FROM tr GROUP BY 1 ORDER BY 1""")
q("sale_quantum", """SELECT count(*) n, sum(CASE WHEN abs(sale_amount*10 - round(sale_amount*10))<1e-9 THEN 1 ELSE 0 END) one_decimal,
  sum(CASE WHEN abs(sale_amount - round(sale_amount))<1e-9 THEN 1 ELSE 0 END) integer_valued FROM tr""", True)
out.write_text(json.dumps(R, indent=2, default=str), encoding="utf-8")
for k,v in R.items():
    if k not in ("weekend_not_holiday_dates","weekday_holiday_dates","monthly_rows"): print(k, "=>", json.dumps(v, default=str))
print("weekend_not_holiday", [r["dt"] for r in R["weekend_not_holiday_dates"]])
print("weekday_holiday", [r["dt"] for r in R["weekday_holiday_dates"]])
print("monthly", [(r["ym"], r["n"], r["series"]) for r in R["monthly_rows"]])
