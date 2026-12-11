"""FreshRetailNet-LT source contract, manifest checks and a pure-Python Silver oracle.

Never accesses the network and never imports Spark. The Spark implementation lives in
pipelines/batch/import_freshretailnet.py and is regression-tested against `evaluate_row`.

Verified semantics (revision dcf724623c45d4b0029521297618eff1a95668ec, full-dataset profiling):
- hours_stock_status: 24 values per day, index = hour of day 0..23, value 1 = out of stock.
  stock_hour6_22_cnt equals the number of 1 values over indices 6..21 on 100% of rows
  (hours 06:00-22:00, end exclusive, 16 hours).
- sale_amount and hours_sale are publisher-normalized quantities (unknown coefficient).
  sale_amount equals sum(hours_sale) on 100% of rows (max abs diff 2.8e-14).
- discount is a ratio of the regular price (1.0 = no discount, 0.9 = 10% off), not a price.
- holiday_flag marks non-working days (weekends and public holidays; make-up working days are 0).
  This is an observed pattern, not a publisher definition.
- Weather variables are constant per store and day.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

DATASET_IDENTITY = "freshretailnet_lt"
REPO_ID = "Dingdong-Inc/FreshRetailNet-LT"
PINNED_REVISION = "dcf724623c45d4b0029521297618eff1a95668ec"
LICENSE = "CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = (
    "FreshRetailNet-LT, Dingdong Inc., https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT, "
    f"revision {PINNED_REVISION}, CC BY 4.0. Validated and aggregated by STOKORA; sales are publisher-normalized."
)
SCHEMA_VERSION = 1
SPLITS = ("train", "eval")
HOURS = 24
STOCKOUT_VALUE = 1
BUSINESS_WINDOW = (6, 22)  # [start, end) hour indices
BUSINESS_HOURS = BUSINESS_WINDOW[1] - BUSINESS_WINDOW[0]
SALES_UNIT = "normalized_sales_index"
DAILY_HOURLY_TOLERANCE = 1e-6

# name -> logical type as reported by Parquet/Arrow at the pinned revision
EXPECTED_SCHEMA = (
    ("city_id", "int64"), ("store_id", "int64"), ("management_group_id", "int64"),
    ("first_category_id", "int64"), ("second_category_id", "int64"), ("third_category_id", "int64"),
    ("product_id", "int64"), ("dt", "string"), ("sale_amount", "double"),
    ("hours_sale", "list<double>"), ("stock_hour6_22_cnt", "int32"), ("hours_stock_status", "list<int32>"),
    ("activity_flag", "int32"), ("discount", "double"), ("holiday_flag", "int32"),
    ("precpt", "double"), ("avg_temperature", "double"), ("avg_humidity", "double"), ("avg_wind_level", "double"),
)
SOURCE_COLUMNS = tuple(name for name, _ in EXPECTED_SCHEMA)

# Quarantine reason codes (stable identifiers used by Spark and the oracle)
REASONS = {
    "NULL_REQUIRED": "a required source field is missing",
    "INVALID_DATE": "dt is not a valid ISO date",
    "NEGATIVE_SALES": "sale_amount or an hourly sale is negative",
    "HOURLY_LENGTH": "hours_sale or hours_stock_status does not have 24 values",
    "STATUS_DOMAIN": "an hourly stock status is not 0 or 1",
    "DAILY_HOURLY_MISMATCH": "sale_amount differs from sum(hours_sale)",
    "STOCKOUT_COUNT_MISMATCH": "stock_hour6_22_cnt differs from out-of-stock hours 06:00-22:00",
    "DISCOUNT_RANGE": "discount is outside (0, 1]",
    "FLAG_DOMAIN": "activity_flag or holiday_flag is not 0 or 1",
    "WEATHER_RANGE": "precipitation or wind is negative, or humidity outside [0, 100]",
    "DUPLICATE_KEY": "store_id, product_id, dt is not unique within the split",
}


class SourceError(ValueError):
    """A source or manifest failed its contract; message is safe for evidence."""

    def __init__(self, message, *, code="INVALID_INPUT"):
        super().__init__(message)
        self.code = code


def require_real_data_runtime_clearance(role: str = "spark"):
    """Fail-closed gate for real FreshRetailNet-LT processing in the Spark/API runtime (RD2-SEC-01).

    Lifting this gate is an owner security decision recorded in the issue register and in the committed record
    `contracts/security/runtime_clearance.json`, never an agent or environment-variable decision. The decision is
    bound to exact image IDs (checked on the host) and to the measured content fingerprint of the running runtime
    (checked here); any other, modified or revoked runtime raises SECURITY_BLOCKED. Returns clearance provenance.
    """
    from pipelines.security.runtime_clearance import ClearanceError, require_clearance

    try:
        return require_clearance(role=role)
    except ClearanceError as error:
        raise SourceError(f"Real-data Spark processing is blocked by the security gate: {error}",
                          code="SECURITY_BLOCKED") from None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("dataset_identity") != DATASET_IDENTITY:
        raise SourceError("Manifest dataset identity mismatch.", code="MANIFEST_ERROR")
    if manifest.get("revision") != PINNED_REVISION:
        raise SourceError("Manifest revision is not the pinned revision.", code="MANIFEST_ERROR")
    splits = {entry.get("split") for entry in manifest.get("files", [])}
    if splits != set(SPLITS):
        raise SourceError("Manifest must list exactly the train and eval splits.", code="MANIFEST_ERROR")
    return manifest


def verify_files(root: Path, manifest: dict, *, hash_files: bool = True) -> list[dict]:
    """Check presence, regular-file type, size and local SHA-256 of every manifest file."""
    checked = []
    for entry in manifest["files"]:
        path = (root / entry["local_path"]).resolve()
        if root.resolve() not in path.parents:
            raise SourceError("Manifest path escapes the dataset root.", code="MANIFEST_ERROR")
        if path.is_symlink() or not path.is_file():
            raise SourceError(f"Missing or non-regular file for split {entry['split']}.", code="MISSING_INPUT")
        if path.stat().st_size != entry["size_bytes"]:
            raise SourceError(f"Size mismatch for split {entry['split']}.", code="CHECKSUM_MISMATCH")
        if hash_files and sha256_file(path) != entry["sha256_local"]:
            raise SourceError(f"SHA-256 mismatch for split {entry['split']}.", code="CHECKSUM_MISMATCH")
        checked.append({"split": entry["split"], "path": str(path), "sha256": entry["sha256_local"]})
    return checked


def check_schema(fields) -> None:
    """fields: iterable of (name, logical_type) pairs in source order."""
    observed = tuple((name, str(kind).replace("large_list", "list").replace("element: ", "").replace("item: ", ""))
                     for name, kind in fields)
    if observed != EXPECTED_SCHEMA:
        missing = sorted(set(EXPECTED_SCHEMA) - set(observed))
        extra = sorted(set(observed) - set(EXPECTED_SCHEMA))
        detail = "" if (missing or extra) else f" column order differs: observed={[n for n, _ in observed]}"
        raise SourceError(f"Schema drift: missing={missing} unexpected={extra}{detail}", code="SCHEMA_ERROR")


def business_out_hours(status) -> int:
    lo, hi = BUSINESS_WINDOW
    return sum(1 for value in status[lo:hi] if value == STOCKOUT_VALUE)


def censoring_class(stockout_hours: int) -> str:
    if stockout_hours == 0:
        return "uncensored"
    if stockout_hours >= BUSINESS_HOURS:
        return "fully_censored_business_window"
    return "partially_censored"


def sales_state(sale_amount: float, stockout_hours: int) -> str:
    """Keep observed zero sales distinct from stockout-censored zero sales."""
    if sale_amount > 0:
        return "observed_positive" if stockout_hours == 0 else "observed_positive_censored"
    return "observed_zero_available" if stockout_hours == 0 else "observed_zero_censored"


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def evaluate_row(row: dict) -> dict:
    """Silver oracle for one source row (duplicate detection is set-level, see `duplicate_keys`)."""
    reasons = []
    if any(row.get(name) is None for name in SOURCE_COLUMNS):
        reasons.append("NULL_REQUIRED")
        return {"reasons": reasons}
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["dt"]):
            raise ValueError
        business_date = date.fromisoformat(row["dt"])
    except (TypeError, ValueError):
        business_date = None
        reasons.append("INVALID_DATE")
    hourly_sale, status = list(row["hours_sale"]), list(row["hours_stock_status"])
    if len(hourly_sale) != HOURS or len(status) != HOURS:
        reasons.append("HOURLY_LENGTH")
    if row["sale_amount"] < 0 or any(_is_number(v) and v < 0 for v in hourly_sale):
        reasons.append("NEGATIVE_SALES")
    if any(v not in (0, 1) for v in status):
        reasons.append("STATUS_DOMAIN")
    if abs(row["sale_amount"] - sum(hourly_sale)) > DAILY_HOURLY_TOLERANCE:
        reasons.append("DAILY_HOURLY_MISMATCH")
    out_hours = business_out_hours(status)
    if len(status) == HOURS and row["stock_hour6_22_cnt"] != out_hours:
        reasons.append("STOCKOUT_COUNT_MISMATCH")
    if not 0 < row["discount"] <= 1:
        reasons.append("DISCOUNT_RANGE")
    if row["activity_flag"] not in (0, 1) or row["holiday_flag"] not in (0, 1):
        reasons.append("FLAG_DOMAIN")
    if row["precpt"] < 0 or row["avg_wind_level"] < 0 or not 0 <= row["avg_humidity"] <= 100:
        reasons.append("WEATHER_RANGE")
    result = {"reasons": reasons}
    if not reasons:
        result.update({
            "business_date": business_date.isoformat(),
            "stockout_hours_business": out_hours,
            "stockout_hours_24h": sum(1 for v in status if v == STOCKOUT_VALUE),
            "availability_rate_business": (BUSINESS_HOURS - out_hours) / BUSINESS_HOURS,
            "censoring_class": censoring_class(out_hours),
            "sales_state": sales_state(row["sale_amount"], out_hours),
            "discount_rate_off": round(1 - row["discount"], 10),
            "is_discounted": row["discount"] < 1,
        })
    return result


def duplicate_keys(rows) -> set:
    """Keys (split, store_id, product_id, dt) occurring more than once."""
    seen, dupes = set(), set()
    for row in rows:
        key = (row.get("split"), row["store_id"], row["product_id"], row["dt"])
        (dupes if key in seen else seen).add(key)
    return dupes


FIXTURE_IDENTITY = "freshretailnet_lt_fixture"


def synthetic_fixture_rows() -> dict:
    """Project-authored synthetic rows in the source schema (is_simulated). No real observation is copied.

    Returns {"train": [...], "eval": [...]} with valid rows plus one deliberate defect per reason code.
    """
    def row(store, city, product, day, *, out=(), sales=None, discount=1.0, activity=0, holiday=0, **over):
        status = [1 if h < 6 or h >= 22 else 0 for h in range(HOURS)]  # night hours closed / unavailable
        for h in out:
            status[h] = 1
        hourly = sales if sales is not None else [0.0] * 6 + [0.1 * ((product + h) % 4) for h in range(6, 22)] + [0.0] * 2
        hourly = [0.0 if status[h] == 1 and 6 <= h < 22 else v for h, v in enumerate(hourly)]
        base = {
            "city_id": city, "store_id": store, "management_group_id": 1, "first_category_id": 10 + product % 2,
            "second_category_id": 20 + product % 2, "third_category_id": 30 + product, "product_id": product,
            "dt": day, "sale_amount": round(sum(hourly), 10), "hours_sale": hourly,
            "stock_hour6_22_cnt": sum(1 for h in range(6, 22) if status[h] == 1), "hours_stock_status": status,
            "activity_flag": activity, "discount": discount, "holiday_flag": holiday,
            "precpt": 0.5, "avg_temperature": 21.0, "avg_humidity": 60.0, "avg_wind_level": 2.0,
        }
        base.update(over)
        return base

    train = []
    for day_index in range(1, 11):
        day = f"2025-03-{day_index:02d}"
        weekend = 1 if day_index in (1, 2, 8, 9) else 0
        for store, city in ((101, 1), (102, 1), (201, 2)):
            for product in (1, 2, 3):
                out = tuple(range(15, 22)) if (store + product + day_index) % 5 == 0 else ()
                if (store, product, day_index) == (201, 3, 4):
                    out = tuple(range(6, 22))  # fully censored business window
                promo = (product == 2 and day_index in (5, 6))
                train.append(row(store, city, product, day, out=out, holiday=weekend,
                                 activity=1 if promo else 0, discount=0.8 if promo else 1.0))
    # one observed zero-sales day without any stockout
    train.append(row(102, 1, 4, "2025-03-05", sales=[0.0] * HOURS))
    defects = [
        row(301, 3, 1, "2025-03-01", dt="2025-02-30"),
        row(301, 3, 1, "2025-03-02", hours_sale=[0.0] * 10 + [-0.5] + [0.0] * 13, sale_amount=-0.5),
        row(301, 3, 1, "2025-03-03", hours_sale=[0.0] * 23, sale_amount=0.0),
        row(301, 3, 1, "2025-03-04", hours_stock_status=[2] + [0] * 23),
        row(301, 3, 1, "2025-03-05", sale_amount=99.0),
        row(301, 3, 1, "2025-03-06", stock_hour6_22_cnt=7),
        row(301, 3, 1, "2025-03-07", discount=0.0),
        row(301, 3, 1, "2025-03-08", holiday_flag=2),
        row(301, 3, 1, "2025-03-09", avg_humidity=120.0),
        row(301, 3, 1, "2025-03-10", precpt=None),
        row(301, 3, 2, "2025-03-01"),
        row(301, 3, 2, "2025-03-01"),  # duplicate key
    ]
    train.extend(defects)
    evaluation = [row(store, city, product, f"2025-03-{d:02d}")
                  for d in (11, 12) for store, city in ((101, 1), (201, 2)) for product in (1, 2)]
    return {"train": train, "eval": evaluation}
