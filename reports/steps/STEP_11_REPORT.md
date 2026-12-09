# STOKORA — STEP 11 Report (Apache Airflow, Apache Superset, Prometheus & Grafana)

- **STEP:** `STEP 11` | **Branch:** `gemini/step11` | **Base Commit:** `a45c246af4b985e31a4556f3a4f27154dd0eadd` (STEP 10 local commit)
- **Date:** `2026-12-08`
- **Status:** `PASS` (Isolated Synthetic Qualification) | **Canonical & Production Eligibility:** `BLOCKED` (`SEC-01: PARTIAL`, `Supply-chain assurance: FAIL`)

## 1. Contexte & Audit Préliminaire
À l'issue de STEP 10 (`a45c246`), la plateforme disposait du backend analytique/prédictif/décisionnel (`FastAPI` + `Spark MLlib GBT` + `HiGHS`) et du frontend Next.js/GSAP, mais sans orchestration planifiée, sans couche BI en lecture seule isolée par tenant, ni observabilité métrique/alerting. STEP 11 implémente et qualifie en environnement isolé synthétique (`infra/compose/step11-qualify.yml`) Apache Airflow (`LocalExecutor`), Apache Superset (PostgreSQL RLS), Prometheus et Grafana.

## 2. Architecture & Diagrammes Éditables
Cinq diagrammes Mermaid `.mmd` sont versionnés dans `docs/diagrams/` :
- `step11_complete_architecture.mmd`
- `step11_airflow_dependencies.mmd`
- `step11_reporting_publication.mmd`
- `step11_observability_architecture.mmd`
- `step11_failure_recovery.mmd`

## 3. Fichiers Créés / Modifiés
- **Observabilité (`11C`/`11D`) :** `services/api/metrics.py`, `services/api/app.py`, `services/api/step09_routes.py`, `infra/prometheus/prometheus.yml`, `infra/prometheus/alerts.yml`, `infra/grafana/provisioning/**`, `infra/grafana/dashboards/01..06-*.json`
- **Orchestration (`11A`) :** `infra/airflow/dags/stokora_dags.py`, `infra/docker/airflow-step11.Dockerfile`
- **BI & Projection Atomique (`11B`) :** `infra/sql/step11_reporting.sql`, `pipelines/reporting/project_to_postgres.py`, `infra/docker/superset-step11.Dockerfile`, `infra/superset/dashboards/*.json`
- **Stack Isolée & Docs (`11E`) :** `infra/compose/step11-qualify.yml`, `reports/audits/STEP_11_ACCEPTANCE.md`, `reports/performance/STEP_11_BASELINE.md`, `docs/orchestration/AIRFLOW_RUNBOOK.md`, `docs/bi/SUPERSET_DASHBOARDS.md`, `docs/observability/{METRICS_CATALOG,ALERTING_RUNBOOK,GRAFANA_DASHBOARDS}.md`

## 4. Bugs Rencontrés & Correctifs Minimaux
1. **Prometheus `permission denied` sur `/prometheus/queries.active` :** tmpfs monté par défaut `root:root` alors que Prometheus tourne en non-root (`uid=65534`). Corrigé par `uid=65534,gid=65534` (et `uid=472,gid=0` pour Grafana) dans `step11-qualify.yml` en conservant `read_only: true` et `cap_drop: ["ALL"]`.
2. **`ModuleNotFoundError: No module named 'psycopg2'` dans `apache/airflow:slim-2.10.5-python3.12` et `apache/superset:4.1.1` :** Les images officielles slim/base omettent le pilote PostgreSQL. Ajout de deux Dockerfiles minimaux (`airflow-step11.Dockerfile`, `superset-step11.Dockerfile`) installant `psycopg2-binary==2.9.10` (`0` CVE ajoutée vérifié par Trivy).
3. **Superset `POST /api/v1/dashboard/` HTTP 400 :** Clés personnalisées rejetées dans `json_metadata`. Corrigé en passant le schéma Superset standard (`dashboard_title`, `slug`, `published=True`) -> `201 Created` sur les 4 dashboards français.

## 5. Tableau de Tests (Synthèse)
- Airflow (5 DAGs, 9 scénarios dont quality-gate blocking, replay idempotent, calendrier manquant, modèle absent) : **PASS**
- Projection Atomique Gold -> PostgreSQL (`rep-5ce76796c37e4c8a`, 100% réconciliation) + rollback sur échec injecté : **PASS**
- PostgreSQL RLS (`superset_sim_a_ro` vs `superset_sim_b_ro`) + `DELETE` refusé (`42501`) : **PASS**
- Apache Superset (datasource RO RLS, SQL Lab `200`, 4 dashboards français publiés, capture Chrome) : **PASS**
- Prometheus (`25` métriques `stokora_*`, `7` règles) & Grafana (`6` dashboards provisionnés, 2 captures Chrome) : **PASS**
- Injection de panne live (`docker stop stokora-step11-api` -> `StokoraApiDown=firing` -> `docker start` -> résolue) : **PASS**
- Régressions (`36/36` unit/contract/CDC, `20/20` DECISION-01), `74/74` hashes protégés, Gitleaks (`0` fuite sur STEP 11) : **PASS**
- Supply-Chain Trivy `0.77.0` (images upstream Airflow/Superset/Grafana/Prometheus) : **FAIL (gouvernance maintenue)**

## 6. Questions / Réponses Techniques (Minimum 5 Q/R)
1. **Pourquoi ne pas monter `/var/run/docker.sock` dans Airflow ?**
   Le montage du socket Docker équivaut à un accès root sur l'hôte (escalade de privilèges immédiate). Airflow exécute donc les tâches en `LocalExecutor` sur des volumes montés en lecture seule (`ro`) sans accès au daemon Docker.
2. **Comment l'isolation multi-tenant est-elle garantie dans Apache Superset ?**
   Elle n'est pas confiée aux filtres UI : PostgreSQL applique `ENABLE ROW LEVEL SECURITY` sur les 5 tables `reporting.*` avec des politiques dédiées (`pol_sim_a`, `pol_sim_b`) liées à des rôles PostgreSQL distincts en lecture seule (`superset_sim_a_ro`, `superset_sim_b_ro`).
3. **Que se passe-t-il si la projection Gold -> PostgreSQL échoue à mi-parcours ?**
   `project_to_postgres.py` exécute le `TRUNCATE` + `INSERT` + vérification de réconciliation dans une unique transaction ACID. Un échec avant `COMMIT` (prouvé via `STOKORA_REPORTING_INJECT_FAIL=true`) déclenche un `ROLLBACK` complet, laissant le snapshot précédent intact.
4. **Pourquoi la cardinalité des métriques Prometheus est-elle plafonnée ?**
   Des labels contenant `decision_id`, `product_id` ou `user_id` exploseraient la mémoire TSDB de Prometheus. `services/api/metrics.py` normalise chaque route vers son gabarit (`/api/v1/decisions/{decision_id}/approve`) avant incrémentation.
5. **Pourquoi la mise en production reste-t-elle `BLOCKED` malgré le `PASS` fonctionnel de STEP 11 ?**
   Conformément à la politique zéro-CRITICAL / zéro-HIGH, les scans Trivy offline `0.77.0` confirment que les images officielles upstream (Prometheus, Grafana, Airflow, Superset) ainsi que les 24 occurrences HIGH JVM Spark portent des CVE non résolues, consignées sans dérogation dans `PRE_STEP_08_ISSUE_REGISTER.md`.

## 7. Gate de Fin d'Étape
- **Verdict Qualification Isolée STEP 11 :** `PASS`
- **Verdict Canonique / Production :** `BLOCKED`
- **Action suivante :** Revue utilisateur avant tout commit local de `gemini/step11` (aucun commit ni push effectué).
