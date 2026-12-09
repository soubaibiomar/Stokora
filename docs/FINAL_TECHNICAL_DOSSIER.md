# STOKORA — Dossier Technique Final (PFE EMSI 5IADM)

> **Avertissement de provenance :** L'ensemble des résultats analytiques, prédictifs et décisionnels présentés dans ce dossier repose exclusivement sur des **données synthétiques contrôlées** (`is_simulated=true`, jeu `simulator:sim-spec-v1-seasonal_ml-42` couvrant `2023-01-01` à `2025-12-31`). Aucune donnée commerciale réelle ni donnée M5 non autorisée n'a été importée ou exposée.

---

## 1. Présentation générale de STOKORA
STOKORA est une plateforme distribuée d'intelligence analytique, prédictive et décisionnelle pour la gestion des stocks multi-tenants et multi-sites. Conçue dans le cadre du projet de fin d'études d'ingénierie (EMSI — 5IADM), elle relie une architecture Lakehouse Lambda (PostgreSQL, Debezium CDC, Kafka, Spark, Delta Lake, Great Expectations), un moteur de prévision Spark MLlib suivi par MLflow, un solveur mathématique MILP (HiGHS) sous contrainte budgétaire avec validation humaine transactionnelle, une API FastAPI sécurisée, une application Next.js/GSAP en français, ainsi que des briques d'orchestration (Airflow), BI (Superset) et observabilité (Prometheus/Grafana).

## 2. Contexte et problématique
Les distributeurs multi-sites subissent simultanément des **ruptures de stock** (ventes perdues, demande censurée) et des **surstocks** (capital immobilisé évalué au coût d'acquisition). Les outils classiques séparent le suivi historique (BI), la prévision de la demande (ML) et l'arbitrage budgétaire des commandes (RO). STOKORA unifie ces trois niveaux tout en garantissant l'isolation multi-tenant, la traçabilité des snapshots et le contrôle humain obligatoire sur chaque décision d'achat.

## 3. Objectifs fonctionnels
1. Ingestion reproductible (batch et CDC temps réel) vers un Lakehouse Medallion (Bronze, Silver, Gold).
2. Qualité des données automatisée et quarantaine explicite sans perte silencieuse.
3. Réponse vérifiée aux cinq questions métier (A01, A02, P01, P02, D01).
4. Prévisions reproductibles sans fuite temporelle (*data leakage*) avec visibilité de la censure de rupture.
5. Optimisation budgétaire exacte en centimes avec cycle de validation humaine et journal d'audit immuable.

## 4. Les cinq questions métier (formulations officielles préservées)
- **A01 — Business Intelligence :** *Quels sont les produits les plus touchés par les ruptures de stock et les surstocks, en fonction des sites et des périodes ?*
- **A02 — Business Intelligence :** *Comment évoluent les ventes en fonction des saisons, des jours fériés et des événements commerciaux ?*
- **P01 — Machine Learning :** *Quelle sera la demande de chaque produit au cours des sept prochains jours afin d'anticiper les risques de rupture et de surstock ?*
- **P02 — Machine Learning :** *Quels produits connaîtront une augmentation significative de la demande pendant les périodes saisonnières ?*
- **D01 — Optimisation décisionnelle :** *Quels produits doivent être réapprovisionnés en priorité avec un budget limité ?*

## 5. Analyse des besoins
- **Fonctionnels :** Multi-tenant (`SIM_A`, `SIM_B`), multi-sites (`SIM_SITE_1`, `SIM_SITE_2`), séparation stricte coût d'acquisition vs prix de vente, monnaie `MAD`, validation humaine (`pending_human_approval` -> `approved` / `rejected`).
- **Non fonctionnels :** Exécution sur poste 16 Go RAM via profils Docker, reproductibilité déterministe (`seed=42`), sécurité zero-CRITICAL / zero-HIGH pour la mise en production, aucun secret dans le code source.

## 6. Architecture Lambda
Voir [step12_lambda_architecture.mmd](diagrams/step12_lambda_architecture.mmd). La couche Batch traite les historiques complets vers Bronze/Silver/Gold Delta ; la couche Speed capture les mutations PostgreSQL via Debezium Connect (mTLS) et Kafka (TLS 1.3 + ACL) vers Spark Structured Streaming ; la couche Serving expose les snapshots Gold et prévisions committés via FastAPI et PostgreSQL RLS.

## 7. Architecture logicielle
Découplage strict entre les pipelines de données (`pipelines/`), le moteur mathématique autonome (`services/decision/`), le backend API (`services/api/`), le BFF/frontend (`services/web/`) et l'infrastructure déclarative (`infra/`). Aucune formule KPI ni calcul d'optimisation n'est dupliqué dans l'interface utilisateur.

## 8. Architecture Docker
Voir [step12_docker_topology.mmd](diagrams/step12_docker_topology.mmd). Tous les conteneurs éligibles s'exécutent en `read_only: true`, `cap_drop: ["ALL"]`, `no-new-privileges:true`, sans montage du socket Docker. La stack de démonstration isolée (`infra/compose/step12-demo.yml`, `878 MiB` RAM) n'altère jamais l'environnement canonique `stokora-local`.

## 9. Modèle de données
Voir [step12_data_model_er.mmd](diagrams/step12_data_model_er.mmd). Sept domaines observables (`sites`, `product_catalog`, `calendar_events`, `sales_daily`, `inventory_daily`, `supplier_constraints`, `budget_scenarios`) strictement cloisonnés par `tenant_id`, complétés par les tables transactionnelles `step09.*` (décisions, scénarios, allocations budgétaires, audit) et `reporting.*` (projection BI avec RLS).

## 10. Provenance et qualité des données
Chaque table conserve `dataset`, `snapshot_id`, `is_simulated=true`, `available_at` et empreintes SHA-256. Les validations Great Expectations et Spark vérifient la conservation des stocks (`closing = opening + receipts + adjustments - sales`), l'absence de stock physique négatif, la distinction entre zéro valide et observation manquante, et routent toute anomalie vers `silver_business_quarantine`.

## 11. Ingestion batch
Voir [step12_batch_pipeline.mmd](diagrams/step12_batch_pipeline.mmd). `pipelines/batch/import_business_sim.py` vérifie le manifeste SHA-256 du profil `seasonal_ml` (`176,592` enregistrements observables sur `1,096` jours) et publie en Delta Bronze de manière idempotente.

## 12. Ingestion CDC et streaming
Voir [step12_cdc_streaming.mmd](diagrams/step12_cdc_streaming.mmd). PostgreSQL WAL -> Debezium Connect (mTLS) -> Kafka (TLS 1.3 + ACL) -> Spark Structured Streaming avec politique *fail-closed* sur checkpoint périmé et préservation intégrale des offsets.

## 13. Bronze, Silver et Gold
Voir [step12_bronze_silver_gold.mmd](diagrams/step12_bronze_silver_gold.mmd). Six marts Gold analytiques publiés atomiquement derrière `business_snapshot_manifest` : `inventory_daily_metrics`, `inventory_period_metrics`, `stock_risk_product_site` (A01) et `sales_seasonal_metrics`, `sales_event_metrics`, `product_seasonal_rankings` (A02).

## 14. Business Intelligence
Les indicateurs A01 (taux de rupture, taux de surstock, disponibilité, couverture, rotation, valeur immobilisée au coût d'acquisition) et A02 (tendances saisonnières, uplift comparable des événements commerciaux avec mention explicite *association observée / calendrier simulé*) sont servis par FastAPI et projetés vers `stokora_reporting`.

## 15. Machine Learning
Voir [step12_ml_lifecycle.mmd](diagrams/step12_ml_lifecycle.mmd). `32` features distribuées Spark sans fuite temporelle (`tests/ml/test_leakage.py`), split chronologique strict avec test 2025 figé :
- **P01 (7 jours) :** `mllib_gbt_regressor` produisant 7 prévisions journalières + agrégat hebdomadaire sur horizons complets uniquement.
- **P02 (saisonnalité, seuil expérimental 20 %) :** approche duale `p02_rf_regressor` (demande) + `p02_logistic_classifier` (hausse significative).

## 16. Évaluation des modèles
- **P01 (Test 2025 figé) :** `MAE = 3.0578`, `WAPE = 23.17%`, `RMSE = 4.3756`, `MASE = 0.6306`, `Bias = -0.0933` (meilleure baseline `MAE = 3.6606`). Limite documentée : MAE sur observations censurées par rupture = `10.5988` (`WAPE 119.73%`) vs `2.9181` hors censure.
- **P02 (Test 2025 figé, seuil expérimental 20 %) :** `p02_logistic_classifier` (modèle de classification retenu) `F1 = 0.8312`, `PR-AUC = 0.8725` ; `p02_rf_classifier` (classifieur alternatif) `F1 = 0.8101`, `PR-AUC = 0.9139` ; `p02_rf_regressor` (régression continue) `MAE = 1.3356`.
- **Parité gelée STEP 07 (re-vérifiée STEP 12) :** `783` origines, `16,443` prévisions ; Naive `0.86125 / 21.2327%`, Seasonal Naive `0.03000 / 0.7396%`, Moving Average `0.73806 / 18.1955%`.

## 17. Optimisation mathématique (D01)
Voir [step12_forecast_to_optimization.mmd](diagrams/step12_forecast_to_optimization.mmd). Solveur MILP **HiGHS** (`services/decision/solver.py`) travaillant en centimes entiers exacts (`to_minor_units`, aucun `float` binaire pour les budgets), respectant budget global, quantités entières, MOQ, multiples de commande, délais fournisseurs, réceptions attendues et priorités produits, vérifié contre `6` oracles exhaustifs et `20/20` tests solveur.

## 18. API et sécurité
Voir [step12_auth_abac.mmd](diagrams/step12_auth_abac.mmd). `23` routes OpenAPI versionnées (`/api/v1/*`) avec JWT HS256 dérivé serveur, ABAC/RBAC (`analyst`, `approver`, `admin`), isolation `SIM_A`/`SIM_B` prouvée (`403`), protection CSRF et exposition interne `/metrics`.

## 19. Application Next.js et GSAP
Application `services/web` (Next.js, React, TypeScript, Tailwind CSS, GSAP, Recharts) en français avec BFF serveur (aucun secret JWT exposé au navigateur), support `prefers-reduced-motion`, et mise en page responsive vérifiée sans débordement horizontal sur 6 largeurs (`375px` à `1920px`).

## 20. Workflow de validation humaine
Voir [step12_decision_approval_sequence.mmd](diagrams/step12_decision_approval_sequence.mmd). Toute recommandation naît en `pending_human_approval`. L'approbation/rejet exige le rôle `approver`, verrouille l'allocation budgétaire (`SELECT FOR UPDATE`), bloque les doubles approbations (`409 Conflict`), empêche toute commande automatique et inscrit une trace immuable dans `step09.decision_audit_log`.

## 21. Apache Airflow
Voir [step11_airflow_dependencies.mmd](diagrams/step11_airflow_dependencies.mmd). Cinq DAGs (`LocalExecutor`, `airflow_meta`, `catchup=False`, `max_active_runs=1`, zéro socket Docker) qualifiés sur 9 scénarios (dont blocage aval sur échec quality gate et calendrier futur indisponible). *Statut sécurité STEP 12A : `apache/airflow:slim-3.4.0-python3.12` reste BLOQUÉ (`6C/460H`).*

## 22. Apache Superset
Voir [step11_reporting_publication.mmd](diagrams/step11_reporting_publication.mmd). Projection atomique ACID vers `stokora_reporting` + Row-Level Security PostgreSQL (`superset_sim_a_ro` / `superset_sim_b_ro`, `DELETE` refusé `42501`), 4 définitions de dashboards français sans secret (`infra/superset/dashboards/`). *Statut sécurité STEP 12A : `apache/superset:6.1.0` reste BLOQUÉ (`21C/876H`).*

## 23. Prometheus et Grafana
Voir [step11_observability_architecture.mmd](diagrams/step11_observability_architecture.mmd). `25` métriques `stokora_*` à faible cardinalité (`services/api/metrics.py`), `7` règles d'alerte (`infra/prometheus/alerts.yml`), `6` dashboards Grafana provisionnés (`30/30` panneaux vérifiés), alerte `StokoraApiDown` testée en panne réelle + résolution. *Statut sécurité STEP 12A : `prom/prometheus:v3.16.0` (`0C/2H`) et `grafana/grafana:13.4.0` (`0C/9H`) restent BLOQUÉS sous politique zéro-HIGH.*

## 24. Tests et qualification
- `36/36` tests unitaires/contrats/CDC, `20/20` tests solveur DECISION-01, `9/9` endpoints live A01–P02 `200 OK`, cycle transactionnel D01 complet, `9/9` scénarios Airflow (STEP 11), `74/74` empreintes SHA-256 protégées intactes, `0` fuite Gitleaks sur STEP 11/12.

## 25. Performances et résilience
Voir [FINAL_PERFORMANCE_BASELINE.md](../reports/performance/FINAL_PERFORMANCE_BASELINE.md). Latences `N=30` : `overview p95=12.64ms`, `forecasts p95=9.37ms`, `optimize p95=732.27ms`. Démarrage à froid `32.1s`, redémarrage API `13.56s`, sauvegarde/restauration logique PostgreSQL vérifiée (`decisions=32/32`, `audit=34/34`).

## 26. Limites
Voir [FINAL_LIMITATIONS.md](FINAL_LIMITATIONS.md). Données 100 % synthétiques ; censure de rupture sur P01 ; blocage supply-chain (24 HIGH JVM Spark + CVE upstream Prometheus/Grafana/Airflow/Superset) interdisant tout déploiement canonique ou production ; conformité visuelle externe `NOT VERIFIED`.

## 27. Perspectives d'amélioration
1. Remédiation upstream des 16 CVE JVM Spark/Delta et passage vers des builds durcis/distroless zéro-HIGH pour Prometheus, Grafana, Airflow et Superset.
2. Intégration d'un fournisseur d'identité (OIDC/Keycloak) et chiffrement TLS de bout en bout.
3. Correction de la censure de demande (modèles Tobit / survie) et validation sur données retail réelles dûment autorisées.
4. Tests de reprise après sinistre hors hôte (*off-host DR*) et calibrage de vrais SLO de production.
