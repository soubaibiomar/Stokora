# STOKORA — Plateforme Décisionnelle Big Data & Réapprovisionnement

![Architecture](https://img.shields.io/badge/Architecture-Lambda%20%2B%20M%C3%A9daillon-1B365D)
![Delta Lake](https://img.shields.io/badge/Delta%20Lake-4.4.1-0F766E)
![Apache Spark](https://img.shields.io/badge/Apache%20Spark-4.2.1-E25A1C)
![Next.js](https://img.shields.io/badge/Next.js-16.5.1%20Light%20UI-111827)
![Trivy](https://img.shields.io/badge/Trivy%2035%2F35-0%20CRITICAL%20%2F%200%20HIGH-15803D)
![Gouvernance](https://img.shields.io/badge/Gouvernance-Loi%2009--08%20%26%20RGPD-334155)

**STOKORA** est une plateforme décisionnelle Big Data de bout en bout conçue pour le pilotage des stocks et le réapprovisionnement multi-sites : elle réconcilie des historiques batch et un flux CDC temps réel dans un Lakehouse Delta, entraîne des modèles de prévision à 7 jours sous Spark MLlib et formule des recommandations d'achat sous contraintes budgétaires (solveur HiGHS) soumises à validation humaine obligatoire et journalisées de façon immuable.

> **Cadre académique :** École Marocaine des Sciences de l'Ingénieur (**EMSI Casablanca**) — Filière IIR, 5e année **IADM**, *Projet Processus Décisionnel Big Data*.  
> **Auteurs (binôme) :** Omar Soubaibi & Salma Chah · **Encadrante :** Fethi Fadwa · **Socle code vérifié :** `3b4f6d3`.

---

## Architecture Lambda & Médaillon

La topologie distingue explicitement la **pile applicative active** (`infra/compose/stokora.yml`, flèches pleines) des **surcouches isolées qualifiées** pour le CDC, l'orchestration Airflow et l'observabilité Prometheus/Grafana (flèches pointillées).

```mermaid
flowchart LR
    subgraph SRC["1. Sources de données"]
        SIM["Synthétique sim-spec-v1<br/>(coûts MAD, stocks, délais)"]
        FRN["FreshRetailNet-LT<br/>(ventes normalisées, ruptures)"]
        PGSRC["PostgreSQL WAL<br/>(flux opérationnel CDC)"]
    end

    subgraph ING["2. Ingestion (Batch & Speed)"]
        BATCH["Import Batch SHA-256<br/>(import_business_sim / frn_real)"]
        CDC["Surcouche CDC isolée<br/>Debezium mTLS -> Kafka SASL_SSL -> Spark Stream"]
    end

    subgraph LAKE["3. Lakehouse Delta 4.4.1 (Médaillon)"]
        BRZ[("Bronze<br/>appendOnly + SHA-256")]
        SLV[("Silver<br/>Typage + Quarantaine + GX 1.19.0")]
        GLD[("Gold<br/>6 marts A01/A02 + CUBE SQL + 4 ML + 9 FRN")]
    end

    subgraph MLOPS["4. MLlib & MLOps (surcouches isolées)"]
        MLLIB["Spark MLlib 7 j (LR/RF/GBT)<br/>32 variables anti-fuite + MLflow"]
        AF["Airflow 3 TaskFlow<br/>DAG 7 tâches séquentielles"]
    end

    subgraph SERV["5. Pile Active (infra/compose/stokora.yml)"]
        API["FastAPI (:8000 interne)<br/>JWT HS256 + ABAC/RBAC + HiGHS MILP"]
        PG[("PostgreSQL 16 (stokora-postgres)<br/>step09.* audit immuable + reporting.* RLS")]
        WEB["Next.js 16.5.1 BFF (:3012)<br/>13 routes Thème Clair + CSP nonce + CSRF"]
    end

    subgraph OBS["6. Observabilité (surcouches isolées)"]
        PROM["Prometheus + 6 règles d'alerte"]
        GRAF["Grafana 13.4 (7 panneaux)"]
    end

    SIM --> BATCH --> BRZ
    FRN --> BATCH
    PGSRC -.-> CDC -.-> BRZ
    BRZ --> SLV --> GLD
    GLD -.-> MLLIB -.-> GLD
    AF -.-> SLV
    AF -.-> MLLIB
    GLD --> API
    API <--> PG
    WEB <--> API
    API -.-> PROM -.-> GRAF
```

> **Attention (collision de nom `stokora-postgres`) :** `infra/compose/stokora.yml` et `infra/compose/local.yml` déclarent tous deux un conteneur nommé `stokora-postgres`. Arrêter et retirer les conteneurs du premier projet avant de lancer le second (les volumes nommés sont préservés).

---

## Capacités Clés & Conformité aux 7 Piliers CDC

| Pilier CDC | Implémentation STOKORA | Artefacts suivis dans Git | Statut vérifié |
|---|---|---|---|
| **1. Ingestion & CDC** | Debezium mTLS → Kafka SASL_SSL/ACL → Spark Structured Streaming avec reçus durables (`receipt_id`) et rejeu idempotent (`offset 0`) | [local.yml](infra/compose/local.yml), [compliance-cdc.yml](infra/compose/compliance-cdc.yml), [consume_cdc.py](pipelines/streaming/consume_cdc.py), [merge_bronze.py](pipelines/streaming/merge_bronze.py) | Vérifié en surcouche isolée |
| **2. Lakehouse & Qualité** | Delta Lake `4.4.1` (Bronze/Silver/Gold sans Hive/Derby) + porte distribuée **Great Expectations `1.19.0`** (14 invariants, rapport JSON atomique, quarantaine explicite) | [business.py](pipelines/silver/business.py), [silver.py](pipelines/quality/silver.py), [freshretailnet.py](pipelines/quality/freshretailnet.py), [test_gap_closures_spark.py](tests/integration/lambda/test_gap_closures_spark.py) | Vérifié (Spark/Delta/GX) |
| **3. Analytics & Cube** | `6` marts analytiques A01/A02 + cube multidimensionnel Spark SQL `CUBE(site_id, category_id, period_month)` + garde `NULL` sur `coverage_days` si demande nulle | [business_marts.py](pipelines/gold/business_marts.py), [business_dataset.py](pipelines/generators/business_dataset.py), [compliance_kpis.py](services/api/compliance_kpis.py) | Vérifié (tests Spark & offline) |
| **4. Machine Learning** | Prévision journalière à 7 jours sous **Spark MLlib** (`LinearRegression`, `RandomForestRegressor`, `GBTRegressor`), 32 features sans fuite temporelle, 4 baselines (`lag1`, `lag7`, `MA7`, `MA28`), WAPE/MAE/RMSE/MASE | [p01_forecasting.py](pipelines/ml/step08/p01_forecasting.py), [test_leakage.py](tests/ml/test_leakage.py), [MODEL_EVALUATION.md](docs/ml/MODEL_EVALUATION.md) | Vérifié (exécution & anti-fuite) |
| **5. MLOps** | DAG **Airflow 3** TaskFlow à 7 tâches (`ingest` → `quality` → `publish` → `features` → `train` → `track` → `report`) et suivi **MLflow** | [stokora_synthetic_publication.py](infra/airflow/dags/stokora_synthetic_publication.py), [verify_compliance_airflow.ps1](scripts/verify_compliance_airflow.ps1), [MLFLOW_RUNBOOK.md](docs/ml/MLFLOW_RUNBOOK.md) | Vérifié en surcouche isolée |
| **6. Restitution & Décision** | Application **Next.js `16.5.1`** Thème Clair (`13` routes, « Dépense finale » calculée côté serveur), solveur **HiGHS MILP** en centimes MAD, verrou optimiste `409`, projection ACID D01 + **Prometheus / Grafana** | [solver.py](services/decision/solver.py), [project_to_postgres.py](pipelines/reporting/project_to_postgres.py), [compliance-grafana.yml](infra/compose/compliance-grafana.yml), [verify_compliance_grafana.ps1](scripts/verify_compliance_grafana.ps1) | Vérifié (`web` actif, Grafana isolé) |
| **7. Gouvernance & Sécurité** | Séparation 5 rôles PG (`S01`), RLS + fermeture manifeste (`D-22`), révocation `current.json` fail-closed (`S02`), cookies `Secure` (`S05`), CSP nonce `5/5`, Trivy `35/35` (`0 C / 0 H`), catalogue 22 tables, **Loi 09-08 (CNDP) & RGPD** | [LOI_09_08_RGPD_GOVERNANCE.md](docs/security/LOI_09_08_RGPD_GOVERNANCE.md), [table_catalogue.py](pipelines/realdata/table_catalogue.py), [trivy_scan.sh](scripts/security/trivy_scan.sh), [verify_scan.py](scripts/security/verify_scan.py) | Vérifié (`0 C / 0 H` images actives) |

---

## Provenance & Gouvernance des Données

STOKORA applique une traçabilité stricte des champs ([field_provenance.py](pipelines/realdata/field_provenance.py)) et refuse d'inventer des coûts ou des stocks absents :

| Source | Volumétrie | Champs disponibles | Limites & règles d'honnêteté |
|---|---|---|---|
| **Synthétique** (`sim-spec-v1`) | `176 592` obs. (`seasonal_ml`, `1 096` j) | Ventes, stocks physiques, coûts MAD, prix, MOQ, délais, budgets | Marqué `is_simulated=true` ; supporte A01, A02, P01, P02 et D01 sans revendiquer de gain financier réel |
| **FreshRetailNet-LT** (`CC BY 4.0`) | `7 869 549` obs. train (`22 939` séries) + `70 000` éval. | Indice de ventes normalisé, heures de rupture (6h–21h), hiérarchie | **Aucun coût, prix ni stock physique** → D01 et valeurs monétaires déclarés `Indisponible` ; `48,9 %` de censure de rupture ([protocole](docs/data/FRESHRETAILNET_REAL_PIPELINE.md)) |
| **M5** (Précontrôle) | `30 490` séries (`~68 %` zéros) | Audit statistique en lecture seule (`87,88 s`) | **Précontrôle seul** — ingestion Spark/Delta bloquée tant que la licence commerciale n'est pas autorisée |

---

## Démarrage Rapide & Modes de Démonstration

**Prérequis :** Docker Desktop (Linux `amd64`), Docker Compose v2, PowerShell `5.1` ou `7+`, `8 Gio` de RAM alloués au moteur Docker (noyau Landlock ABI `4+` pour les jobs Spark hors réseau). Aucune installation Python/Java/Spark/PostgreSQL locale n'est requise pour exécuter les conteneurs.

### 1. Pile applicative principale (`stokora` — Web, API, PostgreSQL)

Les images qualifiées (`0 C / 0 H`) et les données de démonstration doivent être présentes sur le poste ([runbook de déploiement](docs/DEPLOYMENT_RUNBOOK.md)).

```powershell
# Contrôle des comptes, politique current.json, secrets et Compose
.\scripts\stokora.ps1 -Action validate

# Démarrage (postgres -> warmup API /health/ready -> web sur http://127.0.0.1:3012)
# Pour une session HTTP locale si le navigateur refuse les cookies Secure :
# $env:STOKORA_COOKIE_SECURE = "false"
.\scripts\stokora.ps1 -Action start

# Projection ACID des marts Gold, prévisions et décisions D01 vers stokora_reporting
.\scripts\stokora.ps1 -Action refresh-reporting
```

| `-Action` | Effet |
|---|---|
| `validate` | Vérifie la configuration, la séparation des 5 mots de passe PG (`S01`) et `current.json` hors Git |
| `start`, `stop`, `restart` | Pilote `stokora-postgres`, `stokora-api` et `stokora-web` en préservant `stokora_app_pgdata` |
| `status` (défaut), `logs` | Affiche l'état Compose ou les `60` dernières lignes de journaux |
| `refresh-reporting` | Projette Gold, prévisions et décisions (`reporting.decisions_summary_d01`) avec contrôle `all_match` |
| `backup` | Exporte `stokora_step09` en SQL UTF-8 sans BOM vers `%TEMP%\stokora_step09_backup.sql` |
| `recover` / `cleanup` | Redémarre l'API jusqu'à disponibilité / retire conteneurs et réseau sans détruire les volumes |

### 2. Surcouche CDC & Rejeu isolée (`stokora-local` / `compliance-cdc`)

> **Important :** exécuter `.\scripts\stokora.ps1 -Action cleanup` avant de lancer `local.yml` pour éviter le conflit sur le nom de conteneur `stokora-postgres`.

```powershell
# Vérification CDC de démonstration (PostgreSQL -> Debezium -> Kafka SASL_SSL -> Spark)
docker compose -p stokora-compliance-cdc -f infra/compose/local.yml -f infra/compose/compliance-cdc.yml up -d --no-build --wait
python scripts/ops/cdc_health.py --project stokora-compliance-cdc --kafka

# Exécution complète de la chaîne locale (tests, génération, pipeline Bronze->Gold, prévisions, rejeu)
docker compose -f infra/compose/local.yml exec spark stokora test
docker compose -f infra/compose/local.yml exec postgres stokora generate
docker compose -f infra/compose/local.yml exec spark stokora pipeline
docker compose -f infra/compose/local.yml exec spark stokora forecast
docker compose -f infra/compose/local.yml exec spark stokora recover
```

### 3. Surcouches isolées MLOps (Airflow/MLflow) & Observabilité (Prometheus/Grafana)

```powershell
# Chaîne Airflow TaskFlow + MLflow (répertoire de preuve vide requis)
pwsh -NoProfile -File scripts/verify_compliance_airflow.ps1 -EvidenceDirectory "$env:TEMP\stokora-airflow-evidence"

# Prometheus (6 règles d'alerte) et Grafana (7 panneaux)
pwsh -NoProfile -File scripts/verify_compliance_monitoring.ps1
pwsh -NoProfile -File scripts/verify_compliance_grafana.ps1 -AirflowEvidenceDirectory "$env:TEMP\stokora-airflow-evidence"
```

### 4. Tests unitaires offline & intégration Spark / Delta / GX isolée

```powershell
# Tests offline (contrats métier, générateur coverage_days NULL, solveur HiGHS, API, anti-fuite ML)
pytest tests/data/test_data01_business_dataset.py tests/decision/test_f08_order_timing.py tests/decision/test_modification.py tests/ml/test_leakage.py tests/api/test_compliance_scope.py tests/api/test_readiness_and_currency.py tests/api/test_decision_store_stale_pool.py

# Intégration isolée Spark SQL CUBE + Great Expectations 1.19.0 Silver gate (hors réseau, dépôt :ro)
docker run --rm --network none -v "${PWD}:/work:ro" -w /work stokora-spark:rd2-sec01-d2 pytest -q tests/integration/lambda/test_gap_closures_spark.py
```

---

## Arborescence du Dépôt (Dossiers Suivis)

```text
STOKORA/
├── contracts/          # Contrats d'événements CDC et contrats KPI métier (A01-D01)
├── data/               # Manifestes sûrs et documentation data (données brutes hors Git)
├── docs/               # ADR (01-lambda..06-isolation), runbooks, sécurité Loi 09-08/RGPD, API
├── infra/              # Dockerfiles, piles Compose (stokora, local, overlays), Airflow DAGs, Prometheus/Grafana
├── pipelines/          # Générateur, batch, streaming CDC, Silver, qualité GX, Gold/CUBE, MLlib/MLflow, reporting
├── reports/            # Audits d'acceptation STEP 01-12, cycles sécurité SEC-01 et conformité CDC
├── scripts/            # CLI unifiée stokora.ps1, scripts de recette CDC/Airflow/Grafana/UI et scans Trivy
├── services/           # Backend FastAPI (api/), moteur d'optimisation HiGHS (decision/), Next.js 16.5.1 (web/)
└── tests/              # Tests data, ML anti-fuite, solveur, API, reporting RLS et intégration Lambda/Spark
```

---

## Sécurité, Gouvernance & Limites Assumées

- **Politique zéro-CRITICAL / zéro-HIGH :** les images actives (`stokora-web:current`, `stokora-api:current`, `stokora-postgres:16`, `stokora-spark:rd2-sec01-d2`) ainsi que les surcouches CDC, Airflow, Prometheus et Grafana scannent à `0 CRITICAL / 0 HIGH` (Trivy `35/35`, [verify_scan.py](scripts/security/verify_scan.py)). L'image amont `apache/superset:6.1.0` demeure bloquée (`21 C / 876 H`) ; l'interface Next.js 13 routes assure la restitution BI qualifiée tandis que les rôles lecture seule `superset_sim_a_ro` / `superset_sim_b_ro` restent verrouillés par RLS et privés d'accès au manifeste global (`D-22`).
- **Conformité Loi marocaine 09-08 (CNDP) & RGPD :** le registre des traitements, la réconciliation du droit à l'effacement avec le journal d'audit append-only (`step09.decision_audit_log`), la matrice de rétention et le lien au catalogue des 22 tables sont formalisés dans [docs/security/LOI_09_08_RGPD_GOVERNANCE.md](docs/security/LOI_09_08_RGPD_GOVERNANCE.md).
- **Limites opérationnelles documentées** ([docs/FINAL_LIMITATIONS.md](docs/FINAL_LIMITATIONS.md)) :
  1. **Volume `stokora_app_pgdata` historique :** un volume initialisé avant la séparation des 5 rôles `S01` requiert une migration ponctuelle (`ALTER ROLE … PASSWORD` + `REVOKE SELECT ON reporting.reporting_snapshot_manifest`) détaillée dans [docs/DEPLOYMENT_RUNBOOK.md](docs/DEPLOYMENT_RUNBOOK.md).
  2. **Premier appel `/decisions` après redémarrage PostgreSQL :** renvoie volontairement un HTTP `503` pour purger le pool de connexions périmées ([test_decision_store_stale_pool.py](tests/api/test_decision_store_stale_pool.py)), puis rétablit le service dès la requête suivante.
  3. **Hors périmètre V1 académique :** IdP/OIDC d'entreprise, terminaison TLS gérée par PKI externe, licence commerciale M5 et mise en production (`Canonical deployment: BLOCKED`, `Production release: BLOCKED`).

### Documentation de référence

- [Guide de démonstration & recette CDC](docs/STOKORA_COMPLIANCE_DEMO.md) · [Runbook de déploiement](docs/DEPLOYMENT_RUNBOOK.md) · [Limites connues](docs/FINAL_LIMITATIONS.md)
- [Gouvernance Loi 09-08 & RGPD](docs/security/LOI_09_08_RGPD_GOVERNANCE.md) · [ADR-01 Choix Lambda](docs/adr/01-lambda.md) · [Contrat API](docs/api/API_CONTRACT.md)
- [Guide développeur](docs/HANDOVER.md) · [Checklist d'installation](docs/HANDOVER_CHECKLIST.md) · [Règles d'ingénierie](AGENTS.md)

---

## Auteurs & Attribution

Projet réalisé en binôme à l'**EMSI Casablanca** (5e année IADM), sous l'encadrement de **Fethi Fadwa** :

- **Omar Soubaibi (`PERS 1`)** — Ingestion CDC/Kafka, Lakehouse Delta/GX/CUBE, pipeline Spark MLlib/MLflow, backend FastAPI/Warmup, orchestration Airflow, observabilité Prometheus/Grafana, sécurité `S01`–`S05` & chaîne Trivy.
- **Salma Chah (`PERS 2`)** — Spécification fonctionnelle F01–F14, provenance des données & catalogue, solveur HiGHS (`F08`/`F09`) et projection D01, KPIs & exports CSV (`F10`/`F13`), interface Next.js Thème Clair (`13` routes), gouvernance Loi 09-08/RGPD et recette.

Le détail vérifiable par domaine et livrable figure dans [docs/STOKORA_CONTRIBUTIONS.md](docs/STOKORA_CONTRIBUTIONS.md).
