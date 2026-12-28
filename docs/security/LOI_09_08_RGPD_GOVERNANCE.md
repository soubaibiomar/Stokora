# STOKORA — Gouvernance des Données, Loi Marocaine 09-08 (CNDP), RGPD & Politique de Rétention

> **Périmètre et transparence académique :** STOKORA (V1, EMSI Casablanca — 5e année IADM) est un prototype décisionnel académique exécuté localement sur des données **synthétiques contrôlées** (`is_simulated=true`, générateur `sim-spec-v1`) et sur le jeu public **anonymisé** `FreshRetailNet-LT` (Dingdong Inc., licence CC BY 4.0). **Aucune certification juridique de conformité à la loi n° 09-08 ou au RGPD n'est revendiquée.** Ce document consolide l'exigence de gouvernance `N-08` (registre des traitements, principes juridiques, droits des personnes vs journal d'audit immuable, politique de rétention et propriété des données) préalablement à tout déploiement sur données d'entreprise réelles.

---

## 1. Registre des activités de traitement et qualification PII

| Domaine / Table ou flux | Contenu exact | Qualification juridique | Données personnelles (PII) ? |
|---|---|---|---|
| **Ventes, stocks, produits, sites, calendrier, fournisseurs** (`sim_*`, `inventory_*`, `sales_*`, `stock_risk_*`, `frn_*`, `reporting.*`) | Identifiants techniques de SKU, magasin, catégorie, quantités, coûts d'acquisition, prix simulés, dates métier | Données opérationnelles / statistiques agrégées | **Non** (aucun client final, aucun nom, adresse, email, téléphone ou identifiant de ticket client) |
| **Flux CDC opérationnel** (`operational.sales_events`, topic Kafka `stokora.operational.sales_events`, `cdc_bronze`) | Mutations `INSERT`/`UPDATE`/`DELETE` de ventes par `tenant_id`, `site_id`, `product_id`, `event_id` | Données transactionnelles stock/ventes | **Non** |
| **Décisions d'achat et audit humain** (`step09.decisions`, `step09.decision_modifications`, `step09.decision_audit_log`) | `created_by`, `decided_by`, `actor_sub`, `actor_roles`, horodatages, `decision_reason` / `reason` (champ texte libre) | Traçabilité d'action salarié / approbateur | **PII potentielle en entreprise** : identifiant nominatif ou rattachable à un employé + risque de saisie libre de PII dans `reason` |
| **Comptes et politique d'accès** (`current.json`, variables d'environnement hors Git, jetons JWT HS256) | `sub` (identifiant de connexion), `roles`, `allowed_sites`, `allowed_products`, `allowed_datasets`, `revoked_through` | Gestion des identités et habilitations (IAM) | **PII potentielle en entreprise** (sans mot de passe dans `current.json` ni dans les claims JWT) |
| **Métriques Prometheus / Grafana** (`/metrics`, `stokora_*`) | Compteurs HTTP, latences, états de disponibilité, MAE d'entraînement | Télémétrie technique à faible cardinalité | **Non** (aucun label utilisateur, adresse IP ou identifiant personnel) |

---

## 2. Principes de conformité : Loi marocaine n° 09-08 (CNDP) et RGPD (UE 2016/679)

### 2.1 Bases légales (Loi 09-08 Art. 4 ; RGPD Art. 6)
- **Données opérationnelles (ventes/stocks/prévisions) :** hors champ PII tant qu'aucun identifiant client ou vendeur nominatif n'est ingéré.
- **Journal de validation humaine (`step09.decision_audit_log`) et habilitations :** en contexte entreprise, le traitement des actions des approbateurs repose sur :
  1. l'**exécution du contrat de travail** et le **contrôle interne des engagements budgétaires** (RGPD Art. 6(1)(b)/(f), Loi 09-08 Art. 4) ;
  2. le **respect d'obligations légales et comptables** de traçabilité des décisions d'achat (RGPD Art. 6(1)(c)).

### 2.2 Minimisation et limitation des finalités (Loi 09-08 Art. 3 ; RGPD Art. 5)
- Aucune donnée client final (CRM, panier nominatif, carte de fidélité, IP client) n'est collectée ni modélisée dans Bronze, Silver, Gold ou `reporting.*`.
- Les secrets et mots de passe sont strictement exclus de Git (contrôle Gitleaks `0` fuite) et de `current.json`.
- Les exports CSV (`/api/v1/exports/alerts.csv`, `/recommendations.csv`) n'exposent que le périmètre autorisé du principal authentifié et neutralisent les injections de formules OWASP (`services/api/compliance_routes.py`).
- **Discipline sur `decision_reason` / `reason` :** le champ motif (`3..500` caractères) doit enregistrer uniquement une justification métier (ex. contrainte fournisseur, rupture magasin) et proscrire toute donnée personnelle tierce.

### 2.3 Pseudonymisation des identifiants acteurs
- Les tables `step09.decisions`, `step09.decision_modifications` et `step09.decision_audit_log` stockent un identifiant technique opaque `actor_sub` / `decided_by` (jamais le nom complet, l'adresse email ni le matricule RH en clair).
- En déploiement entreprise, la table de correspondance `actor_sub ↔ identité nominative` doit rester isolée dans le fournisseur d'identité externe (IdP / OIDC / Keycloak), hors de la base analytique et hors du Lakehouse Delta.

### 2.4 Contrôle d'accès et sécurité technique (Loi 09-08 Art. 23–24 ; RGPD Art. 32)
Les mesures de sécurité techniques effectivement implémentées dans le dépôt couvrent :
- **Cloisonnement des identifiants BD (S01–S05) :** séparation des rôles PostgreSQL (`stokora_admin`, `stokora_api_user`, `stokora_reporting_writer`, `superset_sim_a_ro`, `superset_sim_b_ro`), authentification `scram-sha-256`, privilèges minimaux (`REVOKE UPDATE, DELETE, TRUNCATE ON step09.decision_audit_log`).
- **Isolation multi-tenant et périmètre fin (F14) :** filtrage serveur systématique par `tenant_id`, `site_id`, `product_id`, `dataset` dans l'API (`services/api/auth.py`, `decision_store.py`, `forecast_serving.py`) et Row-Level Security PostgreSQL (`pol_sim_a`, `pol_sim_b`) sur `stokora_reporting`.
- **Révocation immédiate des droits :** relecture atomique de `current.json` avant le cache API avec seuil horodaté `revoked_through` invalidant tout jeton JWT antérieur.
- **Chiffrement et durcissement réseau/conteneurs :** TLS PostgreSQL, SASL_SSL + ACL Kafka, mTLS Debezium Connect, conteneurs `read_only: true`, `cap_drop: ["ALL"]`, `no-new-privileges:true`, CSP avec nonce sur le BFF web, neutralisation CSV (D-22).

### 2.5 Articulation des droits des personnes (Accès, Rectification, Effacement) avec le journal d'audit append-only
En contexte entreprise, les droits d'accès (Loi 09-08 Art. 7 ; RGPD Art. 15), de rectification (Art. 8 / Art. 16) et d'effacement (Art. 8 / Art. 17) se concilient avec l'intégrité comptable du journal `step09.decision_audit_log` (`APPEND-ONLY`) selon trois règles :
1. **Droit d'accès :** extraction ciblée par `actor_sub` via requête administrateur authentifiée sur `step09.decision_audit_log` et `step09.decision_modifications`.
2. **Droit de rectification :** les erreurs d'identité civile sont corrigées exclusivement dans l'IdP externe (sans altérer les lignes d'audit historiques) ; une erreur métier sur une décision d'achat fait l'objet d'une nouvelle transaction tracée (jamais d'écrasement d'historique).
3. **Droit à l'effacement vs obligation d'audit (RGPD Art. 17(3)(b)/(e)) :** le journal d'audit financier ne peut pas être réécrit pendant la durée légale de conservation comptable. L'effacement opérationnel s'effectue par **suppression/rotation du lien `actor_sub ↔ personne physique` dans l'IdP externe** (crypto-shredding / rupture de clé de pseudonymisation), rendant les entrées historiques d'audit non ré-identifiables tout en préservant l'intégrité cryptographique (`input_digest`, `recommendation_digest`) des décisions passées. À l'échéance de la durée légale de rétention, une purge planifiée sur partition temporelle supprime les archives expirées.

### 2.6 Formalités CNDP et transferts hors Maroc (Loi 09-08 Art. 12–21, 43–44)
- **V1 académique :** aucune donnée personnelle réelle traitée ; exécution 100 % locale (`127.0.0.1`, réseau Docker privé), aucun transfert international.
- **Prérequis avant mise en production au Maroc :** déclaration préalable auprès de la **CNDP** (ou demande d'autorisation préalable en cas de transfert hors Maroc vers un pays non reconnu adéquat) + réalisation d'une Analyse d'Impact relative à la Protection des Données (AIPD / DPIA).

---

## 3. Politique de rétention explicite par couche et service

| Actif / Couche | Stockage / Chemin | Rétention V1 (académique) | Rétention cible (entreprise) | Mécanisme de purge / garde |
|---|---|---|---|---|
| **Delta Lake Bronze** (`sim_*`, `cdc_bronze`, `frn_bronze`) | Volumes Delta locaux (`appendOnly=true`) | Conservation intégrale pour reproductibilité des instantanés (`VACUUM` interdit sur volumes protégés) | `24–36 mois` en ligne puis archivage froid chiffré ; `VACUUM` autorisé uniquement après audit d'historique et délai ≥ `168 h` | `pipelines/storage/maintenance.py` (`OPTIMIZE` non destructif) ; `stokora_maintenance` DAG |
| **Delta Lake Silver** (`silver.*` vues dérivées + `silver_business_quarantine`) | Vues dérivées + table Delta quarantaine | Recalculée à la demande depuis Bronze épinglé ; quarantaine conservée par instantané | Quarantaine : `90 jours` après clôture d'incident qualité | Rejeu déterministe depuis versions Bronze épinglées |
| **Delta Lake Gold & Prévisions** (`inventory_*`, `sales_*`, `stock_risk_*`, `demand_forecasts_*`, manifestes) | Volumes Gold & Forecast + `*_snapshot_manifest` | Conservation intégrale des instantanés committés | `36 mois` pour les agrégats mensuels ; `12 mois` pour les prévisions journalières expirées | Compactage `OPTIMIZE` sans `VACUUM` destructif sur instantanés actifs |
| **Kafka CDC & PostgreSQL WAL** (`stokora.operational.sales_events`, offsets Connect) | Volume Kafka + slot de réplication PG | Rétention topic `7 jours` (défaut broker local), plafond WAL `max_slot_wal_keep_size=512MB` | `7–14 jours` avec supervision du lag (`scripts/ops/cdc_health.py`) et resnapshot contrôlé en cas d'expiration | Échec fermé (`failOnDataLoss=true`) si offset expiré |
| **Journal de décisions PostgreSQL** (`step09.decisions`, `decision_modifications`, `decision_audit_log`) | Volume `stokora_app_pgdata` (`stokora_step09`) | Persistant sur toute la durée du projet | `5 à 10 ans` selon obligation fiscale/comptable (Code de commerce marocain), puis anonymisation/purge partitionnée | Append-only strict (`REVOKE UPDATE, DELETE, TRUNCATE`) |
| **Métriques Prometheus & Grafana** | TSDB Prometheus isolée (`compliance-monitoring.yml`) | `15 jours` (défaut Prometheus, stockage éphémère en recette) | `30–90 jours` métriques opérationnelles (aucune PII) | Rétention TSDB native `--storage.tsdb.retention.time` |
| **Sauvegardes logiques UTF-8** | `%TEMP%\stokora_step09_*.sql` via `scripts/stokora.ps1 -Action backup` | Manuelle / jetable hors Git | `30 jours` glissants (quotidien) + `12 mois` mensuels, **chiffrés au repos (AES-256 / KMS)** hors hôte | Exclusion `.gitignore` + contrôle Gitleaks |

---

## 4. Cartographie de propriété des données (lien avec `pipelines/realdata/table_catalogue.py`)

Le catalogue technique exécutable [table_catalogue.py](../../pipelines/realdata/table_catalogue.py) (`build_catalogue`) inventorie automatiquement les **22 tables et vues synthétiques** (7 Bronze, 8 Silver dérivées, 7 Gold dont `silver_business_quarantine`) avec leurs schémas physiques, versions Bronze épinglées, provenance champ par champ (`pipelines/realdata/field_provenance.py`) et contrôles d'accès. Les capacités et unités des jeux autorisés sont exposées via `GET /api/v1/datasets/capabilities` (`pipelines/realdata/api_contracts.py`).

| Couche / Domaine | Entrées catalogue (`table_catalogue.py`) | Propriétaire technique (`owner` dans le catalogue) | Propriétaire métier cible (Data Steward) | Niveau d'accès (`access`) |
|---|---|---|---|---|
| **Bronze synthétique (7 tables)** | `sim_sites`, `sim_product_catalog`, `sim_calendar_events`, `sim_sales_daily`, `sim_inventory_daily`, `sim_supplier_constraints`, `sim_budget_scenarios` | `pipelines.batch.import_business_sim` | Ingénierie Data / Ops | `operator_only` |
| **Bronze CDC & Réel** | `cdc_bronze`, `frn_bronze` | `pipelines.streaming.consume_cdc`, `pipelines.batch.frn_real` | Ingénierie Data | `operator_only` |
| **Silver (8 vues dérivées)** | `silver.sim_*` (7) + `silver.quarantine` | `pipelines.silver.business` (+ porte GX `pipelines.quality.silver`) | Data Quality Steward | `operator_only` |
| **Gold analytique (6 marts + cube SQL)** | `inventory_daily_metrics`, `inventory_period_metrics`, `stock_risk_product_site`, `sales_seasonal_metrics`, `sales_event_metrics`, `product_seasonal_rankings` (+ cube `build_analytical_cube`) | `pipelines.gold.business_marts` | Direction Supply Chain / BI | `tenant_scoped_business_view` |
| **Gold quarantaine (1 table)** | `silver_business_quarantine` | `pipelines.gold.business_marts` | Data Quality Steward | `operator_only` |
| **Prévisions MLlib & MLflow (4 marts)** | `demand_forecasts_daily`, `demand_forecasts_7d`, `seasonal_demand_predictions`, `model_evaluation_metrics` | `pipelines.ml.step08.publish` | Équipe Data Science / MLOps | `tenant_scoped_forecast_engine` |
| **Décisions & Audit transactionnel** | `step09.decision_scenarios`, `step09.decisions`, `step09.decision_modifications`, `step09.budget_allocations`, `step09.decision_audit_log` | `services.api.decision_store` | Direction Achats / DPO (audit) | `tenant_site_product_abac` + `approver` |
| **Projection Reporting BI** | `reporting.stock_performance_a01`, `commercial_events_a02`, `forecasts_7d_p01`, `seasonal_predictions_p02`, `decisions_summary_d01` | `pipelines.reporting.project_to_postgres` | BI / Contrôle de gestion | PostgreSQL RLS (`superset_sim_*_ro`) |
