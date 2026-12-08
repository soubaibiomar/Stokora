# Contrats de données métier — STOKORA (A01, A02, P01, P02, D01)

**Statut :** Contrat de spécification pré-STEP 08 (v1.0, 2026-12-08).
**Périmètre :** Définit les schémas, unités, clés de partitionnement multi-tenant, règles de disponibilité temporelle (`available_at`), règles de simulation (`is_simulated`) et conditions de non-disponibilité pour les cinq exigences métier approuvées ([BUSINESS_REQUIREMENTS.md](../docs/requirements/BUSINESS_REQUIREMENTS.md)).

> **Règle impérative de gouvernance :** Aucune exigence n'est considérée implémentée tant que ses sources de données, transformations, tests d'isolation multi-tenant et métriques d'acceptation ne sont pas effectivement exécutés et vérifiés. Tout KPI dépendant d'une donnée absente (ex. coût d'acquisition, calendrier férié, budget) doit retourner `status = "unavailable"` avec un motif explicite — jamais `0` silencieux ni valeur fabriquée.

---

## A01 — BI : Ruptures de stock et surstocks

**Exigence approuvée (verbatim) :**
> Quels sont les produits les plus touchés par les ruptures de stock et les surstocks, en fonction des sites et des périodes ?

| Champ | Type | Obligatoire | Unité / Règle |
|---|---|---|---|
| `tenant_id` | `STRING` | Oui | Clé d'isolation obligatoire (filtrée côté serveur et SQL) |
| `site_id` | `STRING` | Oui | Identifiant de magasin/site autorisé |
| `product_id` | `STRING` | Oui | Identifiant produit |
| `period_start`, `period_end` | `DATE` | Oui | Bornes UTC de la période agrégée (`period_granularity` ∈ `day`, `week`, `month`) |
| `units_sold` | `LONG` | Oui | `each` (entier ≥ 0, issu de Gold `sales_daily`) |
| `stock_on_hand` | `LONG` | Conditionnel | `each`; `NULL` si aucune observation de stock réelle ou simulée approuvée |
| `stockout_days`, `overstock_days` | `INT` | Conditionnel | Jours dans la période où `stock_on_hand <= 0` ou `coverage_days > overstock_threshold_days` |
| `stockout_rate`, `overstock_rate` | `DOUBLE` | Conditionnel | Ratio `[0.0, 1.0]` sur jours actifs; `NULL` + `kpi_status="unavailable"` si stock absent |
| `inventory_turnover`, `immobilized_value` | `DECIMAL(22,6)` | Conditionnel | Exige `unit_acquisition_cost` (distinct de `sell_price`); `NULL` + `kpi_status="unavailable"` si coût absent |
| `currency` | `STRING` | Conditionnel | ISO-4217 (`MAD`, `USD`, `EUR`, `GBP`) si valeur monétaire renseignée |
| `snapshot_id` | `STRING` | Oui | SHA-256 du snapshot Gold épinglé |
| `is_simulated` | `BOOLEAN` | Oui | `true` pour toute donnée synthétique / scénario simulé |

---

## A02 — BI : Saisonnalité, jours fériés et événements commerciaux

**Exigence approuvée (verbatim) :**
> Comment évoluent les ventes en fonction des saisons, des jours fériés et des événements commerciaux ?

| Champ | Type | Obligatoire | Unité / Règle |
|---|---|---|---|
| `tenant_id`, `site_id`, `product_id` | `STRING` | Oui | Clé d'isolation et de grain |
| `category_id` | `STRING` | Conditionnel | Dimension catégorie approuvée (`NULL` + `unavailable` tant que non mappée en Gold) |
| `business_date` | `DATE` | Oui | Date métier ISO-8601 |
| `season_label` | `STRING` | Oui | Définition calendaire versionnée (`winter`, `spring`, `summer`, `autumn`) |
| `holiday_flag`, `holiday_name` | `BOOLEAN`, `STRING` | Conditionnel | Jointure point-in-time via `available_at <= origin_ts` sur calendrier férié versionné |
| `commercial_event_flag`, `commercial_event_name` | `BOOLEAN`, `STRING` | Conditionnel | Jointure point-in-time sur calendrier d'événements commerciaux versionné |
| `units_sold` | `LONG` | Oui | `each` |
| `baseline_control_units` | `DOUBLE` | Conditionnel | Moyenne de période témoin appariée (hors événement) |
| `observed_uplift_pct` | `DOUBLE` | Conditionnel | Écart relatif observé; **doit porter le libellé `"association observée"` (aucune affirmation causale)** |
| `snapshot_id`, `is_simulated` | `STRING`, `BOOLEAN` | Oui | Provenance et marqueur de simulation |

---

## P01 — ML : Prévision de la demande à 7 jours

**Exigence approuvée (verbatim) :**
> Quelle sera la demande de chaque produit au cours des sept prochains jours afin d'anticiper les risques de rupture et de surstock ?

| Champ | Type | Obligatoire | Unité / Règle |
|---|---|---|---|
| `forecast_run_id` | `STRING` | Oui | Identifiant déterministe du run (STEP 07 / futur STEP 08 MLflow) |
| `tenant_id`, `site_id`, `product_id` | `STRING` | Oui | Clé d'isolation et de série |
| `origin_date` | `DATE` | Oui | Date d'origine du pronostic (aucune fuite `> origin_date`) |
| `horizon_day` | `INT` | Oui | Entier dans `1..7` |
| `target_date` | `DATE` | Oui | `origin_date + horizon_day` |
| `method` | `STRING` | Oui | `naive`, `seasonal_naive`, `moving_average`, ou modèle MLlib versionné (STEP 08+) |
| `predicted_quantity` | `DOUBLE` | Oui | `each`, ≥ `0.0` (`negative_rate = 0.0`) |
| `prediction_lower`, `prediction_upper` | `DOUBLE` | Conditionnel | Bornes d'intervalle de prédiction si supportées par la méthode |
| `fallback_used` | `STRING` | Oui | `none`, `last_observed`, `zero` |
| `snapshot_id`, `is_simulated` | `STRING`, `BOOLEAN` | Oui | Traçabilité Gold + marqueur de simulation |

---

## P02 — ML : Produits à hausse saisonnière significative

**Exigence approuvée (verbatim) :**
> Quels produits connaîtront une augmentation significative de la demande pendant les périodes saisonnières ?

| Champ | Type | Obligatoire | Unité / Règle |
|---|---|---|---|
| `forecast_run_id`, `definition_version` | `STRING` | Oui | Version du modèle et de la définition approuvée de « significative » |
| `tenant_id`, `site_id`, `product_id` | `STRING` | Oui | Clé d'isolation |
| `season_period` | `STRING` | Oui | Période saisonnière cible comparée à une période de référence |
| `expected_demand_units`, `reference_demand_units` | `DOUBLE` | Oui | `each` |
| `uplift_ratio` | `DOUBLE` | Oui | `(expected - reference) / reference` (`NULL` si `reference == 0`) |
| `significance_flag` | `BOOLEAN` | Oui | `true` ssi `uplift_ratio >= threshold` et borne inférieure de confiance positive |
| `confidence_score` | `DOUBLE` | Oui | `[0.0, 1.0]` calibré sur backtest chronologique ≥ 2 cycles annuels |
| `is_simulated` | `BOOLEAN` | Oui | Marqueur de simulation obligatoire |

---

## D01 — Optimisation décisionnelle : Réapprovisionnement sous budget limité

**Exigence approuvée (verbatim) :**
> Quels produits doivent être réapprovisionnés en priorité avec un budget limité ?

| Champ | Type | Obligatoire | Unité / Règle |
|---|---|---|---|
| `recommendation_id`, `forecast_run_id`, `snapshot_id` | `STRING` | Oui | Traçabilité complète décision → prévision → Gold |
| `tenant_id`, `site_id`, `product_id` | `STRING` | Oui | Clé d'isolation |
| `recommended_order_qty` | `LONG` | Oui | `each` (entier ≥ 0, multiple de `moq` / lot si défini) |
| `unit_acquisition_cost`, `estimated_line_cost` | `DECIMAL(22,6)` | Oui | Coût d'acquisition (distinct de `sell_price`); devise ISO-4217 (`currency`) |
| `budget_cap`, `budget_used_cumulative` | `DECIMAL(22,6)` | Oui | Contrainte dure : `SUM(estimated_line_cost) <= budget_cap` |
| `priority_rank` | `INT` | Oui | Rang entier ≥ 1 (1 = priorité la plus élevée) |
| `lead_time_days`, `safety_stock_units` | `INT`, `LONG` | Oui | Hypothèses explicites exposées à l'opérateur |
| `assumptions_json` | `STRING` | Oui | Hypothèses complètes (horizon, taux de service, stock courant, réceptions attendues) |
| `approval_status` | `STRING` | Oui | `pending_human_approval`, `approved`, `rejected` — **aucune commande automatique en V1** (`purchase_order_approved` requis) |
| `is_simulated` | `BOOLEAN` | Oui | `true` pour toute recommandation sur données simulées |
