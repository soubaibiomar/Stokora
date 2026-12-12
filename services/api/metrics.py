"""STEP 11C: Zero-dependency low-cardinality Prometheus OpenMetrics instrumentation for STOKORA API & Pipelines."""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import threading
import time
from typing import Any

# Strictly bounded histogram buckets (seconds) for HTTP, DB, and MILP solver latency
HTTP_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
SOLVER_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

HTTP_METHODS = frozenset(("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"))


def pipeline_samples() -> list[str]:
    """Read an atomically published Airflow result, with a fixed metric schema."""
    path = os.environ.get("STOKORA_AIRFLOW_RESULT_PATH")
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as stream:
            payload = json.loads(stream.read(16384))
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict) or type(payload.get("success")) is not int:
        return []
    if payload["success"] == 0:
        return ["stokora_airflow_last_dag_success 0"]
    if payload["success"] != 1:
        return []
    fields = {
        "success": "stokora_airflow_last_dag_success",
        "training_seconds": "stokora_airflow_training_seconds",
        "model_validation_mae": "stokora_airflow_model_validation_mae",
        "baseline_validation_mae": "stokora_airflow_baseline_validation_mae",
    }
    return [f"{metric} {value}" for key, metric in fields.items()
            if isinstance(value := payload.get(key), (int, float))
            and not isinstance(value, bool) and 0 <= value <= 1e12 and math.isfinite(value)]


class MetricsRegistry:
    """Thread-safe low-cardinality Prometheus text-format registry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.start_time = time.time()
        self.http_requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self.http_errors: dict[tuple[str, str], int] = defaultdict(int)
        self.http_active: int = 0
        self.http_hist_buckets: dict[tuple[str, str, float], int] = defaultdict(int)
        self.http_hist_sum: dict[tuple[str, str], float] = defaultdict(float)
        self.http_hist_count: dict[tuple[str, str], int] = defaultdict(int)

        # Optimization & Approval metrics (low-cardinality only)
        self.solver_status_total: dict[str, int] = defaultdict(int)
        self.solver_hist_buckets: dict[float, int] = defaultdict(int)
        self.solver_hist_sum: float = 0.0
        self.solver_hist_count: int = 0
        self.approval_transitions: dict[str, int] = defaultdict(int)
        self.approval_conflicts: dict[str, int] = defaultdict(int)

        # Emit a pipeline gauge only after its producer reports an observation.
        self.gauges: dict[str, float] = {}

    def inc_active(self, delta: int) -> None:
        with self._lock:
            self.http_active = max(0, self.http_active + delta)

    def observe_http(self, method: str, route: str, status_code: int, duration_s: float) -> None:
        method = method if method in HTTP_METHODS else "OTHER"
        sc = str(status_code)
        with self._lock:
            self.http_requests[(method, route, sc)] += 1
            if status_code >= 400:
                self.http_errors[(route, sc)] += 1
            self.http_hist_sum[(method, route)] += duration_s
            self.http_hist_count[(method, route)] += 1
            for b in HTTP_BUCKETS:
                if duration_s <= b:
                    self.http_hist_buckets[(method, route, b)] += 1

    def observe_solver(self, status: str, duration_s: float) -> None:
        with self._lock:
            self.solver_status_total[status] += 1
            self.solver_hist_sum += duration_s
            self.solver_hist_count += 1
            for b in SOLVER_BUCKETS:
                if duration_s <= b:
                    self.solver_hist_buckets[b] += 1

    def observe_approval(self, outcome: str, *, conflict: str | None = None) -> None:
        with self._lock:
            self.approval_transitions[outcome] += 1
            if conflict:
                self.approval_conflicts[conflict] += 1

    def set_gauge(self, name: str, value: float) -> None:
        with self._lock:
            self.gauges[name] = float(value)

    def render(self, *, engine: Any = None, forecast_engine: Any = None, decision_store: Any = None) -> str:
        lines: list[str] = []
        with self._lock:
            lines.append("# HELP stokora_api_uptime_seconds Process uptime in seconds")
            lines.append("# TYPE stokora_api_uptime_seconds gauge")
            lines.append(f"stokora_api_uptime_seconds {time.time() - self.start_time:.3f}")

            lines.append("# HELP stokora_api_active_requests Currently in-flight HTTP requests")
            lines.append("# TYPE stokora_api_active_requests gauge")
            lines.append(f"stokora_api_active_requests {self.http_active}")

            lines.append("# HELP stokora_api_requests_total Total HTTP requests by method, normalized route, and status")
            lines.append("# TYPE stokora_api_requests_total counter")
            for (m, r, sc), val in sorted(self.http_requests.items()):
                lines.append(f'stokora_api_requests_total{{method="{m}",route="{r}",status="{sc}"}} {val}')

            lines.append("# HELP stokora_api_errors_total Total HTTP 4xx/5xx errors by normalized route and status")
            lines.append("# TYPE stokora_api_errors_total counter")
            for (r, sc), val in sorted(self.http_errors.items()):
                lines.append(f'stokora_api_errors_total{{route="{r}",status="{sc}"}} {val}')

            lines.append("# HELP stokora_api_request_duration_seconds HTTP request latency histogram")
            lines.append("# TYPE stokora_api_request_duration_seconds histogram")
            for (m, r), cnt in sorted(self.http_hist_count.items()):
                for b in HTTP_BUCKETS:
                    b_val = self.http_hist_buckets.get((m, r, b), 0)
                    lines.append(f'stokora_api_request_duration_seconds_bucket{{method="{m}",route="{r}",le="{b}"}} {b_val}')
                lines.append(f'stokora_api_request_duration_seconds_bucket{{method="{m}",route="{r}",le="+Inf"}} {cnt}')
                lines.append(f'stokora_api_request_duration_seconds_sum{{method="{m}",route="{r}"}} {self.http_hist_sum[(m, r)]:.6f}')
                lines.append(f'stokora_api_request_duration_seconds_count{{method="{m}",route="{r}"}} {cnt}')

            # Solver metrics
            lines.append("# HELP stokora_solver_runs_total Total HiGHS MILP solves by status")
            lines.append("# TYPE stokora_solver_runs_total counter")
            for st, val in sorted(self.solver_status_total.items()):
                lines.append(f'stokora_solver_runs_total{{status="{st}"}} {val}')

            lines.append("# HELP stokora_solver_duration_seconds HiGHS MILP solve duration histogram")
            lines.append("# TYPE stokora_solver_duration_seconds histogram")
            for b in SOLVER_BUCKETS:
                lines.append(f'stokora_solver_duration_seconds_bucket{{le="{b}"}} {self.solver_hist_buckets.get(b, 0)}')
            lines.append(f'stokora_solver_duration_seconds_bucket{{le="+Inf"}} {self.solver_hist_count}')
            lines.append(f"stokora_solver_duration_seconds_sum {self.solver_hist_sum:.6f}")
            lines.append(f"stokora_solver_duration_seconds_count {self.solver_hist_count}")

            lines.append("# HELP stokora_approval_conflicts_total Approval conflict rejections by reason")
            lines.append("# TYPE stokora_approval_conflicts_total counter")
            for reason, val in sorted(self.approval_conflicts.items()):
                lines.append(f'stokora_approval_conflicts_total{{reason="{reason}"}} {val}')

            for gname, gval in sorted(self.gauges.items()):
                lines.append(f"# TYPE {gname} gauge")
                lines.append(f"{gname} {gval}")

        # Engine cache & DB pool counters
        if engine is not None:
            em = getattr(engine, "metrics", {})
            lines.append("# TYPE stokora_cache_hits_total counter")
            lines.append(f'stokora_cache_hits_total{{engine="business"}} {em.get("cache_hits", 0)}')
            lines.append("# TYPE stokora_cache_misses_total counter")
            lines.append(f'stokora_cache_misses_total{{engine="business"}} {em.get("cache_misses", 0)}')
            lines.append("# TYPE stokora_query_timeouts_total counter")
            lines.append(f'stokora_query_timeouts_total{{engine="business"}} {em.get("timeouts", 0)}')
        if forecast_engine is not None:
            fm = getattr(forecast_engine, "metrics", {})
            lines.append(f'stokora_cache_hits_total{{engine="forecast"}} {fm.get("cache_hits", 0)}')
            lines.append(f'stokora_cache_misses_total{{engine="forecast"}} {fm.get("cache_misses", 0)}')
            lines.append(f'stokora_query_timeouts_total{{engine="forecast"}} {fm.get("timeouts", 0)}')
        if decision_store is not None:
            dm = getattr(decision_store, "metrics", {})
            lines.append("# TYPE stokora_db_queries_total counter")
            lines.append(f'stokora_db_queries_total {dm.get("db_queries", 0)}')
            lines.append("# TYPE stokora_db_tx_commits_total counter")
            lines.append(f'stokora_db_tx_commits_total {dm.get("tx_commits", 0)}')
            lines.append("# TYPE stokora_db_tx_rollbacks_total counter")
            lines.append(f'stokora_db_tx_rollbacks_total {dm.get("tx_rollbacks", 0)}')

        lines.extend(pipeline_samples())
        return "\n".join(lines) + "\n"


REGISTRY = MetricsRegistry()
