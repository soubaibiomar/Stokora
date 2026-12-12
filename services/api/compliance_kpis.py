"""CDC F07 (justified risk alerts) and F10 / §4.4 (stockout episodes and duration) computed from committed Gold rows.

Every figure is derived from `inventory_daily_metrics` of the committed snapshot, scoped to the principal's tenant and
authorized sites/products (same reader as the other analytical endpoints). Missing observations are never counted as
stockouts or zero sales: they break an episode and are reported as a data-quality warning instead.
"""

from __future__ import annotations

from pyspark.sql import Window
from pyspark.sql import functions as F

from services.api.serving import _authorized_mart, _envelope, _fmt_dec

PRIORITY_LABELS = {1: "critique", 2: "elevee", 3: "moyenne"}
QUALITY_LOOKBACK_DAYS = 28


def _observed(df):
    return df.where(~F.coalesce(F.col("is_missing_observation"), F.lit(True)))


def _filters(params: dict) -> dict:
    return {k: params[k] for k in ("site_id", "product_id", "category_id") if params.get(k)}


def stockout_episodes_df(daily):
    """Gaps-and-islands over observed stockout days: consecutive calendar days of one series form one episode."""
    series = ["tenant_id", "site_id", "product_id"]
    so = _observed(daily).where(F.col("is_stockout"))
    w = Window.partitionBy(*series).orderBy("business_date")
    grp = F.datediff(F.col("business_date"), F.lit("1970-01-01")) - F.row_number().over(w)
    return (
        so.withColumn("episode_grp", grp)
        .groupBy(*series, "category_id", "episode_grp")
        .agg(F.min("business_date").alias("start_date"), F.max("business_date").alias("end_date"), F.count("*").alias("duration_days"))
    )


def query_stockout_episodes(spark, gold_root, manifest, principal, params) -> dict:
    daily = _authorized_mart(spark, gold_root, manifest, principal, "inventory_daily_metrics", _filters(params))
    last_date = _observed(daily).agg(F.max("business_date").alias("d")).first().d
    ep = stockout_episodes_df(daily).withColumn("is_ongoing", F.col("end_date") == F.lit(last_date))
    agg = ep.agg(
        F.count("*").alias("episodes"),
        F.coalesce(F.sum("duration_days"), F.lit(0)).alias("total_days"),
        F.avg("duration_days").alias("avg_days"),
        F.max("duration_days").alias("max_days"),
        F.sum(F.when(F.col("is_ongoing"), 1).otherwise(0)).alias("ongoing"),
        F.countDistinct("site_id", "product_id").alias("series_affected"),
    ).first()
    limit, offset = params["limit"], params["offset"]
    rows = ep.orderBy(F.desc("duration_days"), "site_id", "product_id", "start_date").limit(offset + limit).collect()[offset:offset + limit]
    return {
        **_envelope(manifest, principal),
        "kpi": "stockout_episodes",
        "definition": "Episode = suite de jours calendaires consecutifs observes avec is_stockout ; un jour non observe interrompt l'episode.",
        "period_end": last_date.isoformat() if last_date else None,
        "summary": {
            "stockout_episodes": int(agg.episodes or 0),
            "cumulative_stockout_days": int(agg.total_days or 0),
            "avg_episode_days": round(float(agg.avg_days), 4) if agg.avg_days is not None else None,
            "max_episode_days": int(agg.max_days) if agg.max_days is not None else None,
            "ongoing_episodes": int(agg.ongoing or 0),
            "series_affected": int(agg.series_affected or 0),
        },
        "pagination": {"limit": limit, "offset": offset, "total_count": int(agg.episodes or 0)},
        "items": [
            {
                "site_id": r.site_id, "product_id": r.product_id, "category_id": r.category_id,
                "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
                "duration_days": int(r.duration_days), "is_ongoing": bool(r.is_ongoing),
            }
            for r in rows
        ],
    }


def alerts_df(daily, coverage_threshold_days: float):
    """Latest observed state per series -> typed, prioritised, explained alerts with per-series quality signals."""
    series = ["tenant_id", "site_id", "product_id"]
    obs = _observed(daily)
    last_obs = obs.groupBy(*series).agg(F.max("business_date").alias("business_date"))
    latest = obs.join(last_obs, series + ["business_date"], "inner")

    end = daily.groupBy(*series).agg(F.min("business_date").alias("series_start"),
                                     F.max("business_date").alias("series_end"))
    window_rows = daily.join(end, series).where(F.datediff("series_end", "business_date") < QUALITY_LOOKBACK_DAYS)
    quality = window_rows.groupBy(*series).agg(
        (F.least(F.lit(QUALITY_LOOKBACK_DAYS), F.datediff(F.max("series_end"), F.min("series_start")) + 1)
         - F.countDistinct(F.when(~F.coalesce(F.col("is_missing_observation"), F.lit(True)),
                                  F.col("business_date")))).alias("missing_days_28d"),
        F.max("series_end").alias("series_end"),
    )
    episodes = stockout_episodes_df(daily)
    ongoing = episodes.join(last_obs, series).where(F.col("end_date") == F.col("business_date")).select(*series, F.col("duration_days").alias("ongoing_stockout_days"))

    cov = F.col("coverage_days").cast("double")
    kind = (
        F.when(F.col("is_stockout"), F.lit("rupture"))
        .when(F.col("closing_inventory") < F.col("safety_stock_units"), F.lit("risque_rupture"))
        .when(cov.isNotNull() & (cov < F.lit(coverage_threshold_days)), F.lit("risque_rupture"))
        .when(F.col("is_overstock"), F.lit("surstock"))
    )
    priority = (
        F.when(F.col("is_stockout"), F.lit(1))
        .when(F.col("closing_inventory") < F.col("safety_stock_units"), F.lit(2))
        .otherwise(F.lit(3))
    )
    reason = (
        F.when(F.col("is_stockout"), F.format_string("Rupture constatée le %s : stock de clôture %d, épisode en cours de %d jour(s).",
                                                     F.col("business_date").cast("string"), F.col("closing_inventory"), F.coalesce("ongoing_stockout_days", F.lit(1))))
        .when(F.col("closing_inventory") < F.col("safety_stock_units"),
              F.format_string("Stock de clôture %d inférieur au stock de sécurité %d le %s.", F.col("closing_inventory"), F.col("safety_stock_units"), F.col("business_date").cast("string")))
        .when(cov.isNotNull() & (cov < F.lit(coverage_threshold_days)),
              F.format_string("Couverture %.2f j inférieure au seuil %.2f j le %s.", cov, F.lit(float(coverage_threshold_days)), F.col("business_date").cast("string")))
        .when(F.col("is_overstock"),
              F.format_string("Surstock le %s : %d unités en stock, couverture %s, valeur au coût %s %s.",
                              F.col("business_date").cast("string"), F.col("closing_inventory"),
                              F.when(cov.isNotNull(), F.format_string("%.2f j", cov)).otherwise(F.lit("indisponible")),
                              F.col("inventory_value_at_cost").cast("decimal(22,2)").cast("string"), F.col("currency")))
    )
    return (
        latest.join(quality, series, "left").join(ongoing, series, "left")
        .withColumn("alert_type", kind).where(F.col("alert_type").isNotNull())
        .withColumn("priority", priority).withColumn("explanation", reason)
        .withColumn("observation_is_stale", F.col("business_date") < F.col("series_end"))
    )


def query_alerts(spark, gold_root, manifest, principal, params) -> dict:
    daily = _authorized_mart(spark, gold_root, manifest, principal, "inventory_daily_metrics", _filters(params))
    if params.get("start_date"):
        daily = daily.where(F.col("business_date") >= params["start_date"])
    if params.get("end_date"):
        daily = daily.where(F.col("business_date") <= params["end_date"])
    df = alerts_df(daily, float(params["coverage_threshold_days"]))
    if params.get("alert_type") == "rupture_et_risque":
        df = df.where(F.col("alert_type").isin("rupture", "risque_rupture"))
    elif params.get("alert_type"):
        df = df.where(F.col("alert_type") == params["alert_type"])
    quarantined = 0
    try:
        q = _authorized_mart(spark, gold_root, manifest, principal, "silver_business_quarantine")
        quarantined = q.count()
    except Exception:  # quarantine mart absent on older snapshots: reported as unknown, never as zero
        quarantined = None
    total = df.count()
    limit, offset = params["limit"], params["offset"]
    rows = (
        df.orderBy("priority", F.desc_nulls_last("ongoing_stockout_days"), F.desc("inventory_value_at_cost"), "site_id", "product_id")
        .limit(offset + limit).collect()[offset:offset + limit]
    )
    items = []
    for r in rows:
        warnings = []
        if manifest["is_simulated"] or bool(r.is_simulated):
            warnings.append("donnees_operationnelles_simulees")
        if r.missing_days_28d:
            warnings.append(f"observations_manquantes:{int(r.missing_days_28d)}/{QUALITY_LOOKBACK_DAYS}j")
        if r.observation_is_stale:
            warnings.append(f"derniere_observation_anterieure_a_la_fin_de_serie:{r.series_end.isoformat()}")
        if r.coverage_days is None:
            warnings.append("couverture_indisponible_demande_nulle")
        items.append({
            "site_id": r.site_id, "product_id": r.product_id, "category_id": r.category_id,
            "alert_type": r.alert_type, "priority": int(r.priority), "priority_label": PRIORITY_LABELS[int(r.priority)],
            "observed_date": r.business_date.isoformat(), "closing_inventory": int(r.closing_inventory),
            "safety_stock_units": int(r.safety_stock_units),
            "coverage_days": float(r.coverage_days) if r.coverage_days is not None else None,
            "ongoing_stockout_days": int(r.ongoing_stockout_days) if r.ongoing_stockout_days is not None else 0,
            "inventory_value_at_cost": _fmt_dec(r.inventory_value_at_cost), "currency": r.currency,
            "explanation": r.explanation, "data_quality_warnings": warnings,
        })
    return {
        **_envelope(manifest, principal),
        "rules": {
            "rupture": "is_stockout au dernier jour observé (priorité critique)",
            "risque_rupture": "stock de clôture < stock de sécurité (priorité élevée) ou couverture < seuil (moyenne)",
            "surstock": "is_overstock au dernier jour observé (priorité moyenne, triée par valeur immobilisée)",
            "coverage_threshold_days": float(params["coverage_threshold_days"]),
            "missing_observation_policy": "jamais assimilée à une vente nulle ni à une rupture",
        },
        "dataset_quality": {"quarantined_records_in_snapshot": quarantined},
        "pagination": {"limit": limit, "offset": offset, "total_count": total},
        "items": items,
    }
