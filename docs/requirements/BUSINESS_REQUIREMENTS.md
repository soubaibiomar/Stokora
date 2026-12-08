# STOKORA business requirements

**Status:** approved by the owner (SEC-01 Cycle 04 brief, 2026-12-07). This document records the five approved business problem statements. It is requirements integration only and authorizes no implementation. STEP 08 remains BLOCKED, and real M5 data remains restricted (Kaggle rules, AGENTS.md §9).

The French wording of each problem statement is the approved wording and must not be paraphrased. The [traceability matrix](BUSINESS_TRACEABILITY_MATRIX.md) maps each requirement to data, implementation, steps and tests.

## Rules that apply to all five requirements

1. **Historical acceptance is unchanged.** STEP 01–07 keep their certified functional acceptance within their approved scope ([certification](../../reports/audits/STOKORA_STEPS_01_07_CERTIFICATION.md)). These requirements do not redefine any earlier criterion. They do not modify the frozen datasets, the STEP 07 benchmark (783 origins, 16,443 rows, 800 scored per method, four reference SHA-256 values) or its MAE/WAPE values.
2. **Data origin is always explicit.** Every synthetic value carries `is_simulated`/`simulated = true`, a scenario or dataset namespace, and its unit. This covers stock, prices, costs, supplier information, events and calendars. Synthetic values are never presented as observed facts.
3. **Selling price is not acquisition cost.** The M5 `sell_price` and the event `unit_price_minor` are retail selling prices. No acquisition cost exists in any current source, and none may be derived from a selling price.
4. **No invented observations.** Supplier, inventory, budget and receipt observations that do not exist stay unavailable. They are not imputed silently (data contract: "Les KPI nécessitant des coûts ou balances absents restent indisponibles").
5. **Association is not causation.** Descriptive analyses (A02) report observed associations. A causal claim needs a separately designed and approved method.
6. **Decision support only.** No purchase order is created automatically in V1 (AGENTS.md §10–11). Recommendations state their assumptions; a human approves.
7. **Tenant and site isolation** applies to every query, API and dashboard, enforced server-side and in the BI data path (AGENTS.md §8).

## A01 — Business Intelligence

> **Quels sont les produits les plus touchés par les ruptures de stock et les surstocks, en fonction des sites et des périodes ?**

Required indicators:
* Quantités vendues
* Taux de rupture
* Taux de surstock
* Rotation des stocks
* Valeur du stock immobilisé
* Disponibilité des produits

Analysis axes: product, site, period.

Definitions to approve before implementation (not yet approved; proposed only):
* **Taux de rupture:** share of product-site-days with on-hand stock ≤ 0 while the product is listed.
* **Taux de surstock:** share of product-site-days with coverage above an approved threshold. Today's Gold uses a scenario assumption of 5 units/day and 20 days; that assumption is not a business rule.
* **Rotation des stocks:** cost of goods sold ÷ average inventory value over the period. It needs acquisition cost.
* **Valeur du stock immobilisé:** on-hand units × acquisition unit cost. It needs acquisition cost.
* **Disponibilité:** share of days in stock.

## A02 — Business Intelligence

> **Comment évoluent les ventes en fonction des saisons, des jours fériés et des événements commerciaux ?**

Required analytical dimensions:
* Produit
* Catégorie
* Site
* Période
* Saison
* Jour férié
* Événement commercial

The analysis is descriptive. Results are presented as **observed associations**, never as causal effects of a season, holiday or event.

## P01 — Machine Learning

> **Quelle sera la demande de chaque produit au cours des sept prochains jours afin d'anticiper les risques de rupture et de surstock ?**

Required explanatory inputs, where the data supports them:
* Historique des ventes
* Saisonnalité
* Prix
* Calendrier

Constraints:
* The seven-day horizon (horizons 1–7) is fixed.
* The frozen STEP 07 benchmark is the comparison baseline for any model.
* MLlib training belongs to STEP 08 and is not authorized.

## P02 — Machine Learning

> **Quels produits connaîtront une augmentation significative de la demande pendant les périodes saisonnières ?**

Future requirements:
* a justified definition of a significant demand increase;
* a defined comparison period;
* seasonal and event-aware features;
* product/site-level predictions;
* chronological validation;
* sufficient historical seasonal coverage;
* prediction uncertainty and quality evaluation.

The current synthetic benchmark history spans about five months of 2024: eligible origins start on 6 January, and the last target date is 31 May. **It cannot validate annual seasonality or real holiday effects**, and no claim of that kind may be made from it.

## D01 — Optimisation décisionnelle (prescriptive analytics)

> **Quels produits doivent être réapprovisionnés en priorité avec un budget limité ?**

Future requirements:
* predicted demand;
* available inventory;
* acquisition cost;
* available budget;
* supplier lead time;
* expected receipts;
* safety stock;
* product priority;
* integer purchase quantities;
* an explicit optimization objective and constraints.

The method is to be evaluated during the business-logic milestone. Candidates include integer linear programming (a bounded knapsack with lead-time and safety-stock constraints) and a greedy priority heuristic as a baseline. The output is a recommendation for human approval, never an automatic order.
