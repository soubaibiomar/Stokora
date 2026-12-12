# C01 — Matrice de traçabilité des exigences (audit initial, base v1.0.0 `e9e2f70`)

La [revue de continuation](CONTINUATION_REPORT.md) documente les statuts F01–F14 et R01–R09
après reprise, avec les commandes et les limites de vérification. Les tableaux ci-dessous
conservent l'état de l'audit initial.

Sources : **CDC** = `cahier_des_charges_STOKORA(_Salma-Chah).pdf` ; **DC** = `dossier_conception_STOKORA(_Salma-Chah).pdf`.
Priorités CDC p.3 : **M** = obligatoire, **S** = souhaitable. Les exigences DC sont des décisions de conception (« proposées »)
qui précisent comment satisfaire le CDC ; elles sont tracées mais leur statut obligatoire découle de l'exigence CDC qu'elles servent.

Règles de verdict : une déclaration Compose, un fichier de test ou un rapport ne sont pas des preuves de fonctionnement.
Un service obligatoire bloqué pour raison de sécurité est `BLOCKED`, jamais `PASS`. « Preuve v1.0.0 » renvoie aux rapports
de qualification existants (`reports/audits/*`) ; ces preuves restent valides pour les ID d'image et commits qu'elles citent,
mais les scénarios R01–R09 seront **réexécutés** en C08.

## 1. Exigences fonctionnelles (CDC §3, p.3)

| ID | Formulation originale | Prio | Implémentation existante (fichiers) | Preuve existante | Verdict initial | Manque / remédiation | Critère d'acceptation final |
|---|---|---|---|---|---|---|---|
| F01 | Centraliser ventes historiques, produits, sites et état des stocks. Preuve : import traçable. | M | `pipelines/batch/import_freshretailnet.py`, `frn_real.py`, `import_business_sim.py`, `pipelines/adapters/*`, `pipelines/generators/business_dataset.py` | FRN-LT 7 869 549 obs. (v1.0.0) ; jeu simulé `is_simulated` | PARTIAL | FRN-LT ne contient ni stock physique ni coût : l'état des stocks provient du jeu simulé séparé. Il manque une table de provenance **par champ** reliant chaque colonne à sa source (réelle / simulée). | Registre de provenance par champ + test qui échoue si un champ simulé est exposé sans `is_simulated` |
| F02 | Recevoir de nouvelles ventes et mouvements via un flux ou CDC. Preuve : événement visible. | M | `pipelines/streaming/consume_cdc.py`, `infra/kafka/connectors`, `infra/compose/streaming.yml` | STEP_05, rejeu FRN 15 739 098 év. | PASS (v1.0.0) | À réexécuter en R01 avec une transaction PostgreSQL réelle → Debezium → Kafka → Spark → Gold. | R01 PASS |
| F03 | Préserver la donnée brute, sa source et son horodatage. Preuve : Bronze consultable. | M | Bronze Delta append-only, colonnes `ingestion_*`, hash source | STEP_04/06, audit historique Delta | PASS (v1.0.0) | Réexécution R01 (provenance visible). | R01 PASS |
| F04 | Refuser ou signaler doublons, quantités incohérentes et valeurs manquantes. Preuve : rapport qualité. | M | `pipelines/quality/silver.py` (contrôles Spark nommés d'après GX ; GX réel seulement sur chemin pandas « legacy »), quarantaine Silver | Tests Silver | PARTIAL | GX n'est pas le moteur de la porte Bronze→Silver du pipeline FRN ; pas de rapport GX persistant. → C04. | Validation GX réelle sur Bronze→Silver, rapport JSON/HTML persistant, cas invalides rejetés (R03) |
| F05 | Reconstituer les stocks et ventes par référence, site et période. Preuve : agrégats Gold exacts. | M | `pipelines/gold/business_marts.py`, `incremental.py`, Gold FRN | Réconciliation Silver↔Gold 0 écart | PASS (v1.0.0) | Stock = simulé uniquement (déclaré). Réexécution R01/R02. | R02 PASS |
| F06 | Prévoir la demande par produit et comparer aux méthodes simples. Preuve : résultats MLflow. | M | `pipelines/ml/frn_*`, baselines, MLflow run `16a7342b…` | Évaluation externe v2 exécutée une fois | PASS (v1.0.0) | Aucune ; ne pas rouvrir le split protégé. | R05 PASS (lecture MLflow, sans réévaluation) |
| F07 | Identifier les références exposées à une rupture ou un surstock. Preuve : alertes justifiées. | M | `/api/v1/inventory/stockouts`, `/overstock` (`services/api/serving.py`) | Tests API | PARTIAL | Pas d'endpoint d'alertes unifié avec **priorité**, **raison explicite** et **avertissement qualité de données** par alerte. | Endpoint `/api/v1/alerts` : type, priorité, explication, avertissements ; tests |
| F08 | Recommander une quantité et une date de commande avec hypothèses visibles. Preuve : calcul traçable. | M | `services/decision/solver.py`, `adapter.py`, `models.py` | DECISION-01 20/20 | PARTIAL | (a) **Aucune date de commande recommandée** ; (b) **réservations absentes** de la position de stock (CDC §4.3 : disponible + commandes en cours − réservées ; DC §5.4) ; (c) avertissement d'incertitude non systématique. | Champs `recommended_order_date`, `reserved_units`, `stock_position`, `warnings[]` ; test exemple CDC §2.2 = 35 unités |
| F09 | Permettre au responsable de valider, **modifier** ou rejeter une suggestion. Preuve : journal de décision. | M | approve/reject (`step09_routes.py`, `decision_store.py`), audit append-only | 23/23 navigateur | **FAIL** | **Modification inexistante** (aucun endpoint, aucun état, aucune colonne). | `POST …/modify` : quantités modifiées validées, valeurs originales conservées, acteur/horodatage/justification audités, verrou/version, 403/409 testés |
| F10 | Présenter disponibilité, rotation, valeur du stock et performance des prévisions. Preuve : dashboard métier. | M | `/api/v1/inventory/metrics`, dashboard web | `functional_ui` 30/30 | PARTIAL | Manquent : **durée cumulée des épisodes de rupture** (CDC §4.4), **statistiques de décisions** (examinées/acceptées/modifiées/rejetées). | KPI exposés par l'API + UI, tests |
| F11 | Orchestrer ingestion, contrôles, calculs et entraînement. Preuve : DAG Airflow. | M | `infra/airflow/dags/stokora_dags.py` (5 DAG isolés, majoritairement `verified_only`) | Profil `blocked-airflow` | **BLOCKED** | Image Airflow : 6 CRITICAL / 460 HIGH ; DAG sans chaîne de bout en bout. → C02. | Image 0 HIGH/CRITICAL ; DAG unique exécuté réellement, échec/retry/reprise prouvés |
| F12 | Surveiller erreurs, latences et disponibilité des services. Preuve : tableau Grafana. | M | `infra/grafana/*`, `infra/prometheus/*`, `/metrics` API | Profils `blocked-grafana`, `blocked-prometheus` | **BLOCKED** | Grafana 9 HIGH, Prometheus 2 HIGH ; tableaux jamais démontrés sur données réelles. → C03. | Images 0 HIGH/CRITICAL ; métriques réelles visibles ; panne/reprise observées |
| F13 | Exporter les alertes et recommandations pour les achats. Preuve : CSV exploitable. | S | — | — | NOT IMPLEMENTED | Endpoint CSV avec neutralisation d'injection de formule (DC §7.6, check 16/21) et filtrage des droits. | Export CSV testé (droits, injection, contenu) |
| F14 | Filtrer sites et références selon les droits. Preuve : test des accès. | S | `auth.py` : `allowed_sites`, `allowed_datasets` | Tests tenant/site 403 | PARTIAL | Pas de restriction par **référence produit**. | Claim `products`, filtrage serveur, tests positifs/négatifs |

## 2. Données, prévisions et décision (CDC §4, p.4 ; DC §2–5)

| ID | Exigence | Source | Verdict initial | Manque |
|---|---|---|---|---|
| D-01 | Coût d'acquisition manquant ⇒ indicateur déclaré indisponible | CDC §4.1 | PASS (v1.0.0, FRN « indisponible ») | — |
| D-02 | Provenance, taille, droits et limites du jeu explicités dans le rapport | CDC §4.1 | PASS (`docs/data/FRESHRETAILNET_LT_PROVENANCE.md`) | Reporter dans le rapport final C09 |
| D-03 | Bronze sans perte avec identifiant de source et horodatage | CDC §4.2 | PASS (v1.0.0) | — |
| D-04 | **Great Expectations** vérifie la qualité avant Silver | CDC §4.2, DC §3.4 | PARTIAL | → C04 |
| D-05 | Gold : ventes/stocks consolidés, indicateurs, **cube Spark SQL**, variables du modèle | CDC §4.2 | PARTIAL | Cube Spark SQL (`CUBE`/`ROLLUP`) non identifié → à implémenter/prouver |
| D-06 | Batch et temps réel réconciliés sans double comptage | CDC §4.2, §5.1 | PASS (v1.0.0) | R02 à réexécuter |
| D-07 | Modèle MLlib 7 jours, information disponible à la date de prédiction, évaluation chronologique, baseline naïve/saisonnière, MLflow, MAE+WAPE, dénominateurs nuls | CDC §4.3, DC §5 | PASS (v1.0.0) | — |
| D-08 | Position de stock = disponible + commandes en cours − réservées | CDC §4.3, DC §5.4 | PARTIAL | Réservations → F08 |
| D-09 | Limites fournisseurs (MOQ, multiples, budget) après formule | DC §5.4 | PASS (solveur) | — |
| D-10 | Hypothèses + avertissement si données incomplètes / prévision incertaine | CDC §4.3, §6.2 | PARTIAL | → F08 `warnings[]` |
| D-11 | KPI disponibilité / ruptures (nombre **et durée**) / valeur immobilisée / couverture / fiabilité / décisions | CDC §4.4 | PARTIAL | → F10 |
| D-12 | Gains financiers présentés seulement comme estimations | CDC §4.4 | PASS (aucun gain affiché) | — |
| D-13 | Données inventaire synthétiques marquées `is_simulated=true` | DC §2.2 | PASS | — |
| D-14 | Proposition : forecast_run_id, stock observé, hypothèses, formule, acteur, row_version ; verrouillage contre double validation | DC §5.4 | PARTIAL | row_version explicite absent (empreinte utilisée) ; formule non exposée → F08/F09 |

## 3. Architecture et technologies (CDC §5–6.1, p.5–7 ; DC §1, §6)

| ID | Technologie / exigence | Statut CDC | Verdict initial | Commentaire |
|---|---|---|---|---|
| A-01 | Lambda implémentée et justifiée | M (choix CDC §5) | PASS | `docs/adr/01-lambda.md` |
| A-02 | Kappa **étudiée** (non implémentée) | M (analyse) | PASS | ADR-01 + guide ch.02 ; à reprendre dans le rapport final |
| A-03 | Bronze/Silver/Gold sur Delta Lake **ou** Iceberg | M | PASS | Delta |
| A-04 | PostgreSQL + Debezium/Kafka Connect **(ou NiFi)** | M ; NiFi = alternative | PASS | NiFi non requis (alternative explicite « ou ») |
| A-05 | Spark SQL, Spark MLlib, feature engineering | M | PASS (MLlib) / PARTIAL (cube SQL) | D-05 |
| A-06 | Great Expectations | M | PARTIAL | C04 |
| A-07 | Airflow | M | BLOCKED | C02 |
| A-08 | MLflow | M | PASS | run `16a7342b…` |
| A-09 | Grafana (incidents) | M | BLOCKED | C03 |
| A-10 | **Superset ou équivalent** pour le tableau de bord ; interface simple de validation des achats | M ; équivalent autorisé | PASS par équivalence (à démontrer) | Superset bloqué (21 CRITICAL) ; l'interface web Next.js + API joue le rôle d'équivalent. Équivalence à documenter et tester (C06). |
| A-11 | Docker Compose, Git, README, jeux/générateurs reproductibles | M | PASS | `infra/compose/stokora.yml` |
| A-12 | MinIO | absent du CDC/DC | NOT APPLICABLE | DC ADR-02 : « Delta Lake sur stockage local ; option stockage objet séparée à valider » — non obligatoire |
| A-13 | Keycloak / OIDC | DC « (option) » | NOT APPLICABLE (option) | JWT HS256 vérifié serveur ; IdP externe déclaré hors V1 |
| A-14 | Profils Compose, réseaux séparés, services internes non publiés | DC §6 | PASS (core) / à vérifier pour Airflow/Grafana | C02/C03 |

## 4. Non fonctionnel, sécurité, gouvernance (CDC §6.2, p.7 ; DC §6.3, §7, §9)

| ID | Exigence | Verdict initial | Manque |
|---|---|---|---|
| N-01 | Chaîne rejouable, erreurs explicites | PASS | — |
| N-02 | Stocks cohérents malgré doublons / retards / corrections | PASS (rejeu, compactage) | Événements tardifs Kafka réel NOT TESTED (v1.0.0 §12) |
| N-03 | Recommandations jamais présentées comme certaines | PARTIAL | `warnings[]` (F08) |
| N-04 | Comprendre rapidement pourquoi un produit est signalé | PARTIAL | Explication par alerte (F07) |
| N-05 | Authentification et rôles ; secrets hors Git | PASS | Gitleaks |
| N-06 | Traçabilité sources / calculs / décisions humaines | PARTIAL | Modification non tracée (F09) |
| N-07 | **Catalogue de métadonnées** documentant tables et propriétaire | PARTIAL | Registre de capacités ≠ catalogue (owner, schéma, lignée, rétention, synchronisation) → C07 |
| N-08 | Analyse loi 09-08 / RGPD avant données personnelles | PARTIAL | Analyse dispersée ; à consolider (C07) |
| N-09 | Déploiement Docker Compose local | PASS | — |
| N-10 | Politique 0 HIGH/0 CRITICAL (règle projet) | PASS (core) / BLOCKED (Airflow, Grafana, Prometheus) | C02/C03 |

## 5. Recette (CDC §7, p.8)

| ID | Résultat observable | Verdict initial | Dépend de |
|---|---|---|---|
| R01 | Historique + nouvelle vente → Bronze, Silver, Gold, sources identifiables | NOT TESTED (dans cette campagne) | F02/F03 |
| R02 | Réinjection d'un événement ne gonfle ni ventes ni stock | NOT TESTED (campagne) ; PASS v1.0.0 | D-06 |
| R03 | Incohérence volontaire signalée par les contrôles qualité | PARTIAL | C04 (GX) |
| R04 | KPI disponibilité, risques, valeur immobilisée si coûts | PARTIAL | F07/F10 |
| R05 | MLlib : évaluation temporelle + référence dans MLflow | PASS v1.0.0 (à relire) | — |
| R06 | Recommandation explicable, vérifiable et **modifiable** | **FAIL** | F08/F09 |
| R07 | Accepter ou rejeter ; décision historisée | PASS v1.0.0 (à réexécuter) | — |
| R08 | **Airflow et Grafana** prouvent exécution et état des services | **BLOCKED** | C02/C03 |
| R09 | Permissions empêchent consultation/modification non autorisée | PASS partiel v1.0.0 | F09/F13/F14 |

## 6. Livrables académiques

Le support EMSI cité par le CDC (« Références de cadrage ») **n'est pas disponible localement**. Les livrables listés par la
directive du propriétaire (rapport 15–20 p., 10–15 diapositives, fiche de contribution, diagrammes Mermaid, procédure de
démonstration, README, rapport de recette) sont pris comme exigences, source = directive propriétaire.

| Livrable | Existant | Verdict initial |
|---|---|---|
| Rapport technique final 15–20 p. | `docs/FINAL_TECHNICAL_DOSSIER.md` (102 lignes, < 15 p.) | FAIL |
| Présentation 10–15 diapositives | absente | NOT IMPLEMENTED |
| Fiche de contribution individuelle | absente | NOT IMPLEMENTED |
| Diagrammes + sources Mermaid | `docs/diagrams/*.mmd` (30 fichiers) ; `architecture_kappa.mmd` cité par le CDC absent | PARTIAL |
| Procédure de démonstration reproductible | `docs/ACADEMIC_DEMO_GUIDE.md` | PARTIAL (sans Airflow/Grafana) |
| README complet / installation | `README.md` (74 lignes) | PARTIAL |
| Rapport de recette final | `reports/audits/FINAL_ACCEPTANCE.md` (v1.0.0, sans R08) | PARTIAL |

## 7. Synthèse initiale

Exigences fonctionnelles M (F01–F12) : 12 — PASS 4 (F02, F03, F05, F06), PARTIAL 5 (F01, F04, F07, F08, F10),
FAIL 1 (F09), BLOCKED 2 (F11, F12). Souhaitables (F13, F14) : 2 — NOT IMPLEMENTED 1, PARTIAL 1.
Recette : R06 FAIL, R08 BLOCKED, R03/R04 PARTIAL. **Conclusion : v1.0.0 n'est pas conforme au cahier des charges.**

Ordre de remédiation retenu (dépendances, pas de durée) : F09 → F08 → F07/F10 → F13/F14 → C04 GX → C02 Airflow →
C03 Prometheus/Grafana → C07 catalogue → C08 R01–R09 → C09 livrables → C10.
