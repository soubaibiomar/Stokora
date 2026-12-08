# STOKORA — D01 Mathematical Optimization Formulation & Solver Contract

**Milestone:** `DECISION-01` (Standalone Budget-Constrained Replenishment Optimization Engine)  
**Model Version:** `d01-milp-v1.0`  
**Business Requirement (verbatim):**
> **D01 — Optimisation décisionnelle :** Quels produits doivent être réapprovisionnés en priorité avec un budget limité ?

**Governance Boundary:**
- Standalone, independently testable Python package (`services/decision/`) using controlled synthetic forecast fixtures.
- **Not** integrated with STEP 08 MLlib/MLflow (`STEP 08` remains `BLOCKED`), **not** exposed via public FastAPI endpoints, and **not** enabled in the reserved `/reapprovisionnement` frontend page.
- All outputs carry `approval_status = "pending_human_approval"` — zero automatic purchase orders or supplier side effects.

---

## 1. Solver Selection & Justification

| Criterion | **SciPy `1.15.3` HiGHS MILP (`scipy.optimize.milp`)** (Selected) | OR-Tools CP-SAT / SCIP |
| :--- | :--- | :--- |
| Integer & binary MILP support | Full MILP (`integrality=1`), exact linear constraints & bounds | Full MILP / CP-SAT |
| Numerical precision & gap reporting | Double-precision HiGHS + exact post-solve integer minor-unit reconciliation; exposes `mip_gap` & `mip_dual_bound` | High precision |
| Time limit & determinism | `options={"time_limit": ...}`, deterministic presolve & single-thread behavior | Supported |
| License | BSD-3-Clause (SciPy) + MIT (HiGHS) | Apache-2.0 |
| Dependency & security footprint | **Already installed & hash-locked in `infra/docker/spark-gx-py312.lock`** (`sha256:271e3713…`), **0 new packages, 0 new CVEs** | Adds ~100 MB native C++ protobuf/abseil/re2 binaries & new CVE surface |
| Docker & Python 3.12 compatibility | Verified inside `stokora-api:api01-s1` (`SCIPY_OK 1.15.3 True`) and host Python | Requires new wheel lock & image rebuild |

**Decision:** Select **`scipy.optimize.milp` (HiGHS)** — zero new dependencies, zero new CVEs, MIT/BSD-licensed, deterministic, and sub-50 ms solve time on 30–500 SKU replenishment scenarios.

---

## 2. Forecast Input Abstraction (STEP 08 Boundary)

Because STEP 08 is `BLOCKED`, `services/decision/models.py` defines an explicit, MLlib-independent `ForecastInputRecord` contract:
- `tenant_id`, `site_id`, `product_id` (isolation key)
- `forecast_origin` (ISO date), `horizon_days` ($H \ge 1$)
- `forecast_quantity` (non-negative `Decimal` units over horizon $H$)
- `forecast_source` (e.g. `"controlled_fixture:d01-sim-v1"` — future STEP 08 will pass `"mllib:<run_id>"`)
- `snapshot_id`, `is_simulated` (`bool`), `available_at` (ISO-8601 UTC timestamp; must not post-date scenario decision timestamp)
- Optional uncertainty bounds (`lower_bound`, `upper_bound`)

Future observed sales and latent simulator ground truth (`sim_demand_ground_truth.csv`) are **strictly prohibited** as production forecast inputs.

---

## 3. Monetary Precision & Exact Integer Scaling

- All monetary inputs (`unit_acquisition_cost`, `budget_cap`) are parsed as exact `Decimal` values and converted to **exact integer minor currency units** (scale $10^2$, e.g. centimes of `MAD`) with strict validation rejecting `NaN`, `Infinity`, negative values, non-positive costs, or fractional sub-centime ambiguity.
- Currency consistency is enforced across the scenario budget and every product line (any mismatch returns `INVALID_INPUT`).
- Post-solution reconciliation recomputes $\sum_i c_i q_i$ in exact Python arbitrary-precision integers and **verifies $\sum_i c_i q_i \le B_{\text{minor}}$** before returning any recommendation. A solution can never exceed the authorized budget due to floating-point rounding.

---

## 4. Mathematical Formulation (`d01-milp-v1.0`)

For a single `(tenant_id, site_id, currency)` scenario with planning horizon $H \ge 1$ days and exact integer budget $B \in \mathbb{Z}_{\ge 0}$:

### Sets & Parameters (for each product $i \in \{1, \dots, n\}$, sorted by `product_id`)
- $c_i \in \mathbb{Z}_{> 0}$: unit acquisition cost in integer minor currency units (distinct from `sell_price`; never substituted).
- $I_i \in \mathbb{Z}_{\ge 0}$: available inventory (`closing_inventory`).
- $R_i \in \mathbb{Z}_{\ge 0}$: expected incoming receipts (`expected_receipts`).
- $S_i \in \mathbb{Z}_{\ge 0}$: safety stock policy (`safety_stock_units`).
- $D_i = \lceil \text{forecast\_quantity}_i \rceil \in \mathbb{Z}_{\ge 0}$: forecast demand over horizon $H$.
- $L_i \in \mathbb{Z}_{\ge 0}$: supplier lead time in days (`lead_time_days`).
- $m_i \in \mathbb{Z}_{\ge 0}$: minimum order quantity (`moq_units`).
- $k_i \in \mathbb{Z}_{\ge 1}$: order lot multiple (`order_multiple`).
- $w_i > 0$: configurable synthetic priority weight (default scenario mapping: Tier `A = 3.0`, `B = 2.0`, `C = 1.0`; documented as configurable synthetic weights, not owner-approved business weights).
- Eligibility: product $i$ is eligible iff `is_eligible == True` and $L_i \le H$.
- Net replenishment requirement:
  $$N_i = \max(0,\; D_i + S_i - I_i - R_i)$$
- Minimum feasible positive lot count: $z_i^{\min} = \lceil \max(m_i, 1) / k_i \rceil$.
- Maximum useful lot count (anti-overstock cap):
  $$z_i^{\max} = \begin{cases} 0 & \text{if } N_i = 0 \text{ or not eligible} \\ \max\bigl(z_i^{\min},\; \lceil N_i / k_i \rceil\bigr) & \text{otherwise} \end{cases}$$

### Decision Variables (for each eligible product $i$ with $N_i > 0$)
- $y_i \in \{0, 1\}$: $1$ iff product $i$ is ordered.
- $z_i \in \mathbb{Z}_{\ge 0}$: integer number of order-multiple lots ($q_i = k_i z_i$).
- $u_i \in \mathbb{Z}_{\ge 0}$: remaining uncovered requirement ($0 \le u_i \le N_i$).

### Constraints
1. **Hard Budget Cap:** $\sum_i (c_i k_i)\, z_i \le B$.
2. **MOQ & Upper Useful Bound:** $z_i^{\min} y_i \le z_i \le z_i^{\max} y_i$.
3. **Uncovered Demand Balance:** $u_i + k_i z_i \ge N_i$, $0 \le u_i \le N_i$.
4. **Ineligible / Lead-Time Exceeding Horizon / Zero Need:** $q_i = 0$, $u_i = N_i$ (explained explicitly in `constraint_explanations`).
5. **Unsupported Constraints (Explicitly Documented):** Aggregate supplier capacity and warehouse storage/volume capacity are absent from `sim_supplier_constraints` and `sim_sites` contracts and are **not fabricated**.

### Objective Function
$$\min \sum_{i=1}^{n} \Bigl( W \cdot w_i \cdot u_i \;+\; \epsilon_{\text{cost}} \cdot (c_i k_i)\, z_i \;+\; \epsilon_{\text{tie}} \cdot \frac{i}{n+1} \cdot u_i \Bigr)$$
- **Primary term** ($W = 10^6$): minimize priority-weighted uncovered requirement.
- **Secondary term** ($\epsilon_{\text{cost}}$ scaled strictly below primary step): minimize total acquisition expenditure, preventing unnecessary overstock and ensuring $q_i = 0$ whenever coverage is unchanged.
- **Tertiary term** ($\epsilon_{\text{tie}}$ scaled strictly below cost step): deterministic tie-breaking by sorted `product_id`.

---

## 5. Output Status Taxonomy

| Status | Meaning |
| :--- | :--- |
| `OPTIMAL` | Proven globally optimal MILP solution (`HiGHS status == 0`) with verified exact integer budget reconciliation |
| `FEASIBLE` | Feasible incumbent returned with non-zero optimality gap |
| `TIME_LIMIT` | Solver deadline reached (`HiGHS status == 1`); never labeled `OPTIMAL` even if a feasible incumbent exists |
| `INFEASIBLE` | Mathematically infeasible constraint set (e.g., mandatory order floor exceeding budget); distinct from zero-budget where $q_i = 0$ is `OPTIMAL` |
| `INVALID_INPUT` | Validation failure (tenant/site/currency mismatch, negative quantity, invalid MOQ/multiple, future `available_at`) |
| `UNAVAILABLE` | Essential operational input missing (e.g., missing `unit_acquisition_cost` or inventory observation) |


## STEP 09B Time-Phased Revision (`d01-milp-v1.1-timephased`, 2026-12-08)

- Extended `services/decision/models.py` and `services/decision/solver.py` with day-by-day pre-arrival inventory balance separating `pre_arrival_unpreventable_shortage` from actionable post-arrival `net_requirement_units`, conservative treatment when receipt schedules are missing (`receipt_schedule_missing_conservative_treatment`), explicit `moq_overstock_units`, `has_feasible_incumbent`, `optimality_gap_unit = "relative_fraction"`, and typed STEP 08/09A adapter (`services/decision/adapter.py`). See [INTEGRATED_DECISION_CONTRACT.md](INTEGRATED_DECISION_CONTRACT.md).
