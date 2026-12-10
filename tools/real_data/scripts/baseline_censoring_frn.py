"""Host DuckDB baseline forecasting and stockout-censoring analysis for FreshRetailNet-LT.

NOT Spark MLlib, NOT model training: deterministic statistical baselines only, because the
Spark/API runtime is not authorized for real data. The publisher eval split is never read.

Protocol (train split only):
  folds: origin O in {2025-06-29 (fold A), 2025-07-06 (fold B)}; targets O+1..O+7 (horizon 1..7)
  eligible series per fold: all 28 history days O-27..O and all 7 target days observed
  censoring: target day is uncensored when stock_hour6_22_cnt = 0 (no out-of-stock hour 06:00-22:00)
  recovery profiles are fitted on days strictly before 2025-06-02 (no leakage into any fold)
Usage: python -I baseline_censoring_frn.py <dataset_root> <output_json>
"""
import json, sys, time
from pathlib import Path
import duckdb

root = Path(sys.argv[1]).resolve(); out = Path(sys.argv[2]).resolve()
TRAIN = (root / "parquet/train/train.parquet").as_posix()
con = duckdb.connect(); con.execute("SET memory_limit='6GB'; SET threads=4; SET preserve_insertion_order=false")
R = {"protocol": __doc__, "timings_s": {}}

def run(name, sql):
    t = time.perf_counter(); con.execute(sql); R["timings_s"][name] = round(time.perf_counter() - t, 2)

def q(name, sql, one=False):
    t = time.perf_counter(); cur = con.execute(sql); cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]; R["timings_s"][name] = round(time.perf_counter() - t, 2)
    R[name] = rows[0] if one else rows
    return R[name]

PROFILE_END = "2025-06-02"
run("load", f"""CREATE TABLE d AS SELECT store_id, product_id, city_id, first_category_id cat1, CAST(dt AS DATE) d,
  sale_amount y, stock_hour6_22_cnt so FROM read_parquet('{TRAIN}')""")
run("folds", """CREATE TABLE folds AS SELECT * FROM (VALUES ('A', DATE '2025-06-29'), ('B', DATE '2025-07-06')) t(fold, o)""")
# eligible series: 28 history + 7 target days present
run("elig", """CREATE TABLE elig AS SELECT f.fold, f.o, d.store_id, d.product_id FROM d JOIN folds f
  ON d.d BETWEEN f.o - 27 AND f.o + 7 GROUP BY ALL HAVING count(*) = 35""")
q("eligible_series", "SELECT fold, count(*) series FROM elig GROUP BY fold ORDER BY fold")

# hourly profile for recovery: category-level and series-level cumulative share of daily sales before hour c,
# fitted on fully available days (all 24 hourly statuses = 0) strictly before PROFILE_END
run("prof_rows", f"""CREATE TABLE prof_rows AS SELECT store_id, product_id, first_category_id cat1, hours_sale hs, sale_amount y
  FROM read_parquet('{TRAIN}') WHERE CAST(dt AS DATE) < DATE '{PROFILE_END}' AND sale_amount > 0
  AND list_sum(hours_stock_status) = 0""")
q("profile_fit_rows", "SELECT count(*) n_days, count(DISTINCT (store_id, product_id)) series FROM prof_rows", one=True)
run("cat_prof", """CREATE TABLE cat_prof AS SELECT cat1, c, sum(list_sum(list_slice(hs, 1, c))) / sum(y) share_before
  FROM prof_rows, range(0, 25) t(c) GROUP BY ALL""")
run("ser_prof", """CREATE TABLE ser_prof AS SELECT store_id, product_id, c, sum(list_sum(list_slice(hs, 1, c))) / sum(y) share_before, count(*) n_days
  FROM prof_rows, range(0, 25) t(c) GROUP BY ALL HAVING count(*) >= 14""")
# hour-level share (not cumulative) for availability-weighted recovery of censored history days
run("cat_hour", """CREATE TABLE cat_hour AS SELECT cat1, h, sum(hs[h + 1]) / sum(y) share FROM prof_rows, range(0, 24) t(h) GROUP BY ALL""")

# history rows with availability-recovered sales: y_rec = y / (sum of category hourly shares over in-stock hours)
run("hist", f"""CREATE TABLE hist AS
  WITH rows AS (
    SELECT e.fold, e.o, t.store_id, t.product_id, t.first_category_id cat1, CAST(t.dt AS DATE) d, t.sale_amount y,
           t.stock_hour6_22_cnt so, t.hours_stock_status st
    FROM read_parquet('{TRAIN}') t JOIN elig e USING (store_id, product_id)
    WHERE CAST(t.dt AS DATE) BETWEEN e.o - 27 AND e.o),
  avail AS (
    SELECT r.fold, r.store_id, r.product_id, r.d, sum(CASE WHEN r.st[ch.h + 1] = 0 THEN ch.share ELSE 0 END) avail_share
    FROM rows r JOIN cat_hour ch ON ch.cat1 = r.cat1 GROUP BY ALL)
  SELECT r.* EXCLUDE (st), a.avail_share,
         CASE WHEN a.avail_share >= 0.2 THEN r.y / a.avail_share END y_rec
  FROM rows r JOIN avail a USING (fold, store_id, product_id, d)""")

run("fc", """CREATE TABLE fc AS
  WITH agg AS (
    SELECT fold, o, store_id, product_id,
      max(CASE WHEN d = o THEN y END) last_y,
      avg(CASE WHEN d > o - 7 THEN y END) ma7,
      avg(y) ma28,
      avg(CASE WHEN so = 0 THEN y END) ma28_avail,
      count(CASE WHEN so = 0 THEN 1 END) n_avail,
      avg(y_rec) ma28_rec,
      avg(CASE WHEN d > o - 7 THEN y_rec END) ma7_rec,
      avg(CASE WHEN y = 0 THEN 1.0 ELSE 0.0 END) zero_share,
      avg(CASE WHEN so > 0 THEN 1.0 ELSE 0.0 END) hist_censored_share
    FROM hist GROUP BY ALL),
  allhist AS (SELECT e.fold, e.store_id, e.product_id, avg(d.y) hist_mean FROM elig e JOIN d USING (store_id, product_id)
              WHERE d.d <= e.o GROUP BY ALL),
  scale AS (SELECT a.fold, a.store_id, a.product_id, avg(abs(a.y - b.y)) mase_scale FROM hist a JOIN hist b
              ON a.fold = b.fold AND a.store_id = b.store_id AND a.product_id = b.product_id AND b.d = a.d - 7 GROUP BY ALL)
  SELECT t.fold, t.store_id, t.product_id, t.city_id, t.cat1, t.d, (t.d - g.o) AS h, t.y, t.so,
    g.last_y f_last, s.y f_snaive, g.ma7 f_ma7, g.ma28 f_ma28, ah.hist_mean f_hist,
    coalesce(g.ma28_avail, g.ma28) f_ma28_avail, coalesce(g.ma28_rec, g.ma28) f_ma28_rec, coalesce(g.ma7_rec, g.ma7) f_ma7_rec,
    g.zero_share, g.hist_censored_share, sc.mase_scale
  FROM (SELECT f.fold, d.* FROM d JOIN folds f ON d.d BETWEEN f.o + 1 AND f.o + 7) t
  JOIN agg g USING (fold, store_id, product_id)
  JOIN allhist ah USING (fold, store_id, product_id)
  JOIN scale sc USING (fold, store_id, product_id)
  JOIN hist s ON s.fold = t.fold AND s.store_id = t.store_id AND s.product_id = t.product_id AND s.d = t.d - 7""")

MODELS = ["f_last", "f_snaive", "f_ma7", "f_ma28", "f_hist", "f_ma28_avail", "f_ma28_rec", "f_ma7_rec"]
run("long", "CREATE TABLE fl AS " + " UNION ALL ".join(
    f"SELECT '{m[2:]}' model, fold, store_id, product_id, city_id, cat1, h, y, so, zero_share, hist_censored_share, mase_scale, {m} f FROM fc"
    for m in MODELS))

METRICS = """count(*) n, avg(abs(f - y)) mae, sqrt(avg((f - y) * (f - y))) rmse, sum(abs(f - y)) / nullif(sum(y), 0) wape,
  sum(f - y) / nullif(sum(y), 0) rel_bias, avg(f - y) mean_error"""
q("overall", f"SELECT model, fold, {METRICS} FROM fl GROUP BY ALL ORDER BY fold, mae")
q("by_exposure", f"""SELECT model, CASE WHEN so = 0 THEN '0 uncensored' WHEN so <= 7 THEN '1-7h' WHEN so <= 15 THEN '8-15h' ELSE '16h full window' END exposure,
  {METRICS} FROM fl GROUP BY ALL ORDER BY model, exposure""")
q("by_horizon", f"SELECT model, h, {METRICS} FROM fl WHERE model IN ('snaive','ma7','ma28','ma28_rec') GROUP BY ALL ORDER BY model, h")
q("by_category_uncensored", f"""SELECT model, cat1, {METRICS} FROM fl WHERE so = 0 AND model IN ('snaive','ma28','ma28_rec') GROUP BY ALL
  HAVING count(*) >= 500 ORDER BY model, cat1""")
q("by_city_uncensored", f"SELECT model, city_id, {METRICS} FROM fl WHERE so = 0 AND model IN ('snaive','ma28','ma28_rec') GROUP BY ALL ORDER BY model, city_id")
q("intermittent", f"""SELECT model, zero_share >= 0.3 intermittent, {METRICS} FROM fl GROUP BY ALL ORDER BY model, intermittent""")
q("history_censoring_uncensored_targets", f"""SELECT model, CASE WHEN hist_censored_share < 0.2 THEN 'a <20%' WHEN hist_censored_share < 0.5 THEN 'b 20-50%' ELSE 'c >=50%' END hist_exposure,
  {METRICS} FROM fl WHERE so = 0 GROUP BY ALL ORDER BY model, hist_exposure""")
q("mase", """SELECT model, fold, avg(mae_s / mase_scale) mase, count(*) series, (SELECT count(*) FROM fc WHERE mase_scale = 0) / 7 zero_scale_rows_excluded_div7
  FROM (SELECT model, fold, store_id, product_id, avg(abs(f - y)) mae_s, any_value(mase_scale) mase_scale FROM fl GROUP BY ALL)
  WHERE mase_scale > 0 GROUP BY ALL ORDER BY fold, mase""")

# Controlled pseudo-stockout experiment on fully available days (truth known): mask hours >= cutoff
run("pseudo", f"""CREATE TABLE pseudo AS SELECT store_id, product_id, first_category_id cat1, CAST(dt AS DATE) d, sale_amount y,
  10 + (hash(store_id, product_id, dt) % 11)::INT AS cutoff, hours_sale hs
  FROM read_parquet('{TRAIN}') WHERE CAST(dt AS DATE) >= DATE '{PROFILE_END}' AND sale_amount > 0 AND list_sum(hours_stock_status) = 0""")
run("pseudo_est", """CREATE TABLE pe AS SELECT p.store_id, p.product_id, p.cat1, p.d, p.y, p.cutoff,
    list_sum(list_slice(p.hs, 1, p.cutoff)) obs,
    cp.share_before cat_share, sp.share_before ser_share
  FROM pseudo p JOIN cat_prof cp ON cp.cat1 = p.cat1 AND cp.c = p.cutoff
  LEFT JOIN ser_prof sp ON sp.store_id = p.store_id AND sp.product_id = p.product_id AND sp.c = p.cutoff""")
q("pseudo_population", "SELECT count(*) AS n_days, count(DISTINCT (store_id, product_id)) series, sum(CASE WHEN ser_share IS NOT NULL THEN 1 ELSE 0 END) with_series_profile FROM pe", one=True)
PM = """count(*) n, avg(abs(est - y)) mae, sum(abs(est - y)) / sum(y) wape, sum(est - y) / sum(y) rel_bias"""
q("pseudo_recovery", f"""
  SELECT 'observed_censored' method, {PM} FROM (SELECT y, obs est FROM pe)
  UNION ALL SELECT 'uniform_window_hours', {PM} FROM (SELECT y, obs * 16.0 / (cutoff - 6) est FROM pe)
  UNION ALL SELECT 'category_profile', {PM} FROM (SELECT y, CASE WHEN cat_share >= 0.2 THEN obs / cat_share ELSE obs END est FROM pe)
  UNION ALL SELECT 'series_profile_else_category', {PM} FROM (SELECT y, CASE WHEN coalesce(ser_share, cat_share) >= 0.2 THEN obs / coalesce(ser_share, cat_share) ELSE obs END est FROM pe)
  ORDER BY mae""")
q("pseudo_recovery_by_cutoff", f"""
  SELECT cutoff, 'observed_censored' method, {PM} FROM (SELECT cutoff, y, obs est FROM pe) GROUP BY cutoff
  UNION ALL SELECT cutoff, 'series_profile_else_category', {PM} FROM (SELECT cutoff, y, CASE WHEN coalesce(ser_share, cat_share) >= 0.2 THEN obs / coalesce(ser_share, cat_share) ELSE obs END est FROM pe) GROUP BY cutoff
  ORDER BY cutoff, method""")

# P02 eligibility: annual-lag availability for the fold-B target week
q("p02_annual_eligibility", """WITH t AS (SELECT DISTINCT store_id, product_id FROM elig WHERE fold = 'B'),
  l1 AS (SELECT store_id, product_id FROM d WHERE d BETWEEN DATE '2025-07-07' - 364 AND DATE '2025-07-13' - 364 GROUP BY ALL HAVING count(*) = 7),
  l2 AS (SELECT store_id, product_id FROM d WHERE d BETWEEN DATE '2025-07-07' - 728 AND DATE '2025-07-13' - 728 GROUP BY ALL HAVING count(*) = 7)
  SELECT (SELECT count(*) FROM t) fold_b_series,
         (SELECT count(*) FROM t JOIN l1 USING (store_id, product_id)) with_lag364_week,
         (SELECT count(*) FROM t JOIN l1 USING (store_id, product_id) JOIN l2 USING (store_id, product_id)) with_lag364_and_lag728_week""", one=True)
q("p02_annual_snaive_vs_weekly", f"""WITH l1 AS (SELECT store_id, product_id, d + 364 td, y ly FROM d)
  SELECT 'annual_snaive_lag364' model, {METRICS} FROM (SELECT f.y, l1.ly f FROM fc f JOIN l1 ON l1.store_id = f.store_id AND l1.product_id = f.product_id AND l1.td = f.d WHERE f.fold = 'B')
  UNION ALL SELECT 'weekly_snaive_same_rows', {METRICS} FROM (SELECT f.y, f.f_snaive f FROM fc f JOIN l1 ON l1.store_id = f.store_id AND l1.product_id = f.product_id AND l1.td = f.d WHERE f.fold = 'B')
  UNION ALL SELECT 'ma28_same_rows', {METRICS} FROM (SELECT f.y, f.f_ma28 f FROM fc f JOIN l1 ON l1.store_id = f.store_id AND l1.product_id = f.product_id AND l1.td = f.d WHERE f.fold = 'B')""")

out.write_text(json.dumps(R, indent=2, default=str), encoding="utf-8")
for k in ("eligible_series", "profile_fit_rows", "overall", "mase", "by_exposure", "pseudo_population", "pseudo_recovery", "p02_annual_eligibility", "p02_annual_snaive_vs_weekly", "history_censoring_uncensored_targets", "intermittent", "timings_s"):
    print(k, "=>", json.dumps(R[k], default=lambda x: round(x, 4) if isinstance(x, float) else str(x)))
