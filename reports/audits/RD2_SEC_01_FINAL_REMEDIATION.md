# STOKORA — RD2-SEC-01 : remédiation finale (Option D) et exécution données réelles

| Champ | Valeur |
|---|---|
| Date | 2026-12-10 |
| Checkout actif | `${USERPROFILE}\Documents\STOKORA-sec01-cycle01`, branche `opus/ui-redesign` |
| Commit de base | `9d173ad` (préservés : `be4aa9d`, `5e15b4e`, `3ca1f74`, `9d173ad`) |
| Décision du propriétaire appliquée | **Option D** : remédiation active, sans acceptation de risque résiduel, sans achat, sans contournement de `require_real_data_runtime_clearance()` |
| Preuves (hors Git, convention du projet) | `${USERPROFILE}\Documents\STOKORA\docs\evidence\rd2-sec01-final\` (ci-après `EV/`) |
| Diagramme | [`docs/diagrams/rd2_sec01_final_remediation.mmd`](../../docs/diagrams/rd2_sec01_final_remediation.mmd) |
| **Verdict global** | **PARTIAL** — Option D **PASS** : candidat `rd2-sec01-d2` à **0 CRITICAL / 0 HIGH** sans suppression, régression synthétique PASS sur digests exacts. Gate données réelles **BLOCKED** : le mécanisme établi exige une décision du propriétaire inscrite au registre ; aucune donnée réelle n'a été traitée. |

Légende : PASS / PARTIAL / FAIL / BLOCKED / NOT TESTED / PLANNED / N/A. « Synthétique » = fixtures générées, marquées `is_simulated` ; « réel » = FreshRetailNet-LT.

## 1. Synthèse

| # | Élément | Statut | Preuve |
|---|---|---|---|
| 1 | Reprise du point de contrôle, base vérifiée (c1 : 0C/2H/15M/1L) | PASS | preuves de la continuation (`docs/evidence/real-data-implementation/security/candidate/`), rapport `REAL_DATA_IMPLEMENTATION_CONTINUATION.md` |
| 2 | Matrice Spark 4.0.5 / 4.1.x / 4.2.x / 4.3.0 | PASS | §3, POM parents Maven Central |
| 3 | Candidat D1 brut (image officielle Spark 4.2.1) | FAIL (3C/62H/75M/1L) → base de D2 | `EV/d1-upstream/` |
| 4 | Candidat D1+D2 retenu : Spark 4.2.1 + Delta 4.4.1 + Jetty 12.1.16 re-shadé | **PASS 0C/0H/5M** | `EV/scan/spark-d2.*`, `EV/scan/api-d2.*` |
| 5 | Durcissement `jarpatch.py` (provenance, ressources, réflexion, ServiceLoader, différentiel amont, ZIP reproductible) | PASS (13/13 tests) | `tests/security/test_spark42_pins.py` |
| 6 | Défaut réel détecté et corrigé (ressources Jetty perdues, d1) | PASS (corrigé dans d2) | `EV/probe/d1_*`, `EV/probe/d2_*` |
| 7 | Reproductibilité hôte/image (analyse par entrée) | PASS (cause prouvée, outil corrigé, octet pour octet en environnement de build) | `EV/reproducibility/` |
| 8 | Régression synthétique sur digests exacts | PASS (après correctif Delta 4.4, §8.2) | `EV/tests/` |
| 9 | STEP 08 E2E puis matérialisation STEP 09 puis STEP 09AB (DATA-01 régénéré) | PASS (10/10, matérialisation OK, 9/9 dont la section Spark auparavant ignorée) | `EV/tests/d2_step08_e2e.log`, `d2_step09_*.log` |
| 10 | Compatibilité journal Delta / checkpoints Structured Streaming 4.0.5 ↔ 4.2.1 | PASS | `EV/tests/delta_streaming_compat.log` |
| 11 | Connecteur Kafka Spark 4.2.1 (broker éphémère SASL, réseau interne) | PASS (connecteur ; chaîne CDC complète NOT TESTED sur d2) | `EV/tests/d2_kafka_connector_probe.log` |
| 12 | Sonde d'isolation d'exécution | PASS | `EV/probe/d2_*` |
| 13 | Interface (catalogue serveur, navigateur) sur API d2 | PASS 33/33 | `EV/ui/` |
| 14 | Performance A/B (benchmark STEP 07 figé) | PASS (mesuré, n = 3 entrelacé) — démarrage à froid +7 %, pic mémoire +8 % | `EV/perf/` |
| 15 | Organisation des dépôts (STOKORA vs STOKORA-sec01-cycle01) | PASS (analyse) ; aucune fusion | `EV/repo/relationship.txt`, §12 |
| 16 | Gate données réelles | **BLOCKED** (décision du propriétaire) | §10 |
| 17 | Bronze/Silver/Gold réels, MLlib réel, rejouage CDC réel | BLOCKED (gate) | — |

## 2. Contexte et audit préliminaire

Le candidat `rd2-sec01-c1` (Spark 4.0.5, re-shading Guava/Jackson, JLine et Jetty retirés de `hadoop-client-runtime`) laissait deux HIGH dans `spark-core_2.13-4.0.5.jar` : CVE-2026-2332 (`jetty-http` 11.0.24) et CVE-2026-10050 (`jetty-security` 11.0.24). Base Trivy figée (Trivy 0.77.0, base `b07b07e7…`, base Java `d565aada…`, mise à jour 2026-12-10) : correctifs 12.1.7/12.0.33/**11.0.29**/9.4.60 (CVE-2026-2332) et 12.1.10/12.0.36/**11.0.31**/9.4.63 (CVE-2026-10050). Jetty 11 public s'arrête à 11.0.26 : aucun correctif public en 11.x ni en 9.4. La ligne 12.1 publique monte à 12.1.16.

## 3. Matrice de compatibilité amont (POM parents, Maven Central)

| Spark | Jetty | Hadoop | Jackson | Guava | Parquet | Kafka | Scala | Java min. | Delta disponible | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| 4.0.5 | 11.0.24 | 3.4.1 | 2.18.6 | 33.4.0 | 1.15.2 | 3.9.1 | 2.13 | 17 | 4.0.1 | base c1 (2 HIGH non corrigeables) |
| 4.1.0 – 4.1.4 | 11.0.26 | 3.4.2 | 2.20.0 → 2.21.2 | 33.4.8 | 1.16.0 | — | 2.13 | 17 | — | rejeté : Jetty 11.0.26 < 11.0.29/11.0.31 |
| 4.2.0 / **4.2.1** | 12.1.8 | 3.5.0 | 2.21.2 | 33.6.0 | 1.17.0 | 3.9.2 | 2.13.18 | 17 | **4.4.0 / 4.4.1** (`delta-spark_4.2_2.13`) | **retenu** (correctif Jetty public sur la même ligne 12.1) |
| 4.3.0 | 12.1.8 | 3.5.0 | 2.21.2 | 33.6.0 | 1.17.0 | 3.9.2 | 2.13 | 17 | **aucun** | rejeté : pas de Delta supporté |

Runtime retenu : image officielle `spark:4.2.1-python3@sha256:2644619a…` (Ubuntu 22.04, OpenJDK 21.0.13, Python 3.10, 277 JAR) comme source des JAR ; exécution sur UBI 10 minimal (`sha256:d878ee3b…`), Red Hat OpenJDK 21, CPython 3.12, utilisateur 1002. PySpark 4.2.1 exige pandas ≥ 2.2.0 (verrou : 2.3.3) et numpy ≥ 1.22 (verrou : 2.2.6) ; pyarrow n'est pas installé (fonctions Arrow non utilisées par STOKORA).

## 4. Candidats Option D

| Candidat | Description | Résultat | Décision |
|---|---|---|---|
| D1 (4.2.1 brut) | image officielle Spark 4.2.1, aucun changement | 3C / 62H / 75M / 1L (Netty 4.2.13, Jackson, Guava, Derby, Thrift, JLine, Snappy, LZ4, Jetty 9.4.58 et Jackson 2.18.6 shadés dans Hadoop, Jackson 2.19.2 dans parquet-jackson, `jetty-security` 12.1.8) | base de travail, non retenu seul |
| D1 (4.1.4 / 4.3.0) | voir §3 | — | rejetés |
| D2 sur 4.0.5 (Jetty 12 dans un runtime Jetty 11) | substitution de ligne majeure | non tenté | rejeté (consigne : pas de Jetty 12 dans un runtime Jetty 11) |
| **D1 + D2 (retenu)** | Spark 4.2.1 + Delta 4.4.1 ; correctif **de même ligne** Jetty 12.1.8 → 12.1.16 par re-shading vérifié ; Guava 33.7.2, Jackson 2.21.9 (Parquet) / 2.18.12 (Hadoop) ; JAR directs Netty 4.2.22, Jackson 2.21.9, Snappy 1.1.10.12, LZ4 1.11.4 ; profil sans Hive/Thrift/DataNucleus/ZooKeeper/Curator/JLine/Derby/Spark Connect (même profil que c1) | **0C / 0H / 5M** | **retenu** |
| D3 | séparation API / Spark | N/A : non nécessaire, D1+D2 atteint 0 HIGH sans nouveau service | non poursuivi |
| D4 | runtime minimal | appliqué uniquement comme retrait de modules inutilisés (déjà qualifié en c1) ; **Jetty conservé** (requis par `SparkContext`) ; l'UI désactivée n'est pas comptée comme remédiation | partiel, non comptabilisé comme correctif |

Contrôle de retrait : seules `libfb303` (Thrift), la REPL `scala-compiler` (JLine) et `SparkCuratorUtil` (Curator) référencent des JAR retirés — identique au profil 4.0.5 qualifié.

## 5. Provenance, intégrité et licences

- 88 artefacts épinglés par `ADD --checksum=sha256:` (`infra/docker/spark42.Dockerfile`, généré par `gen_spark42_dockerfile.py` ; le test `test_dockerfile_is_generated_output` interdit toute dérive). Empreintes recoupées avec les SHA-1 Maven Central (un écart transitoire `netty-codec-http` dû à une réponse `.sha1` vide a été re-vérifié : `EV/acquisition/netty-codec-http-sha1-recheck.txt`).
- Signatures PGP : 91 signatures « Good » (`EV/acquisition/signatures.tsv`). Seule la clé Spark est ancrée dans une source de confiance (fichier `KEYS` Apache) ; les autres clés (Jetty, Jackson, Netty, Guava, Delta…) proviennent d'un serveur de clés : signatures cryptographiquement valides, **identité non ancrée**. `spark-core` de l'image officielle est identique octet pour octet à Maven Central.
- Aucun artefact commercial. Licences : Apache-2.0 (Spark, Delta, Jackson, Guava, Netty, Kafka), EPL-2.0/Apache-2.0 (Jetty) ; fichiers `META-INF` de licence/NOTICE des 4 JAR porteurs conservés (comparaison vendeur/image : 0 perdu) ; provenance du re-shading inscrite dans `META-INF/STOKORA-REMEDIATION.txt`, `/opt/spark/STOKORA-jar-remediation.json`, `/opt/spark/STOKORA-upstream-linkage-gaps.json` et `/opt/spark/STOKORA-jars.sha256` (vérifié par `sha256sum -c` au build).

## 6. Outil `jarpatch.py` : durcissements

| Contrôle | Avant | Après |
|---|---|---|
| Fichiers de service | comparaison d'octets | comparaison sémantique des fournisseurs (`providers()`, commentaires de licence ignorés) + vérification que chaque fournisseur déclaré pour une interface gérée existe |
| Ressources de package (non-classes) | **perdues** lors du remplacement (défaut réel, §8.1) | relocalisées avec leur package ; `reproduce` les compare octet pour octet (`resources=6` pour Jetty) |
| Noms de classes réflexifs | non contrôlés | littéraux `CONSTANT_String` des espaces gérés résolus (71 contrôlés) ; décodage tolérant à l'UTF-8 modifié de la JVM |
| Nouvelles références externes | non contrôlées | calculées par remplacement (`new_external_refs=0` pour les 4 JAR) |
| Lacunes héritées de Spark amont | non distinguées | inventaire différentiel `--emit` (classpath non modifié) puis `--baseline` : 25 héritées, 15 justifiées, 0 non justifiée |
| Métadonnées ZIP | `create_system` dépendant de la plateforme | fixé à 3 (Unix) |

Les 13 références justifiées historiques ont été ré-examinées ; deux nouvelles ont été justifiées après analyse d'atteignabilité : `org/apache/hadoop/yarn/webapp/WebApps$Builder` (serveur web des démons YARN, absent en `local[*]`) et `org/sparkproject/jetty/ee10/plus/webapp/PlusConfiguration` (déjà non chargeable en amont : sa super-classe `ee10/webapp/AbstractConfiguration` n'est pas livrée par Spark). L'analyse de chargement de la sonde (candidat d1, même plan et mêmes 15 classes justifiées : `EV/probe/d1_class_analysis.txt`) montre qu'aucune n'est chargée ; §9.0 pour d2.

## 7. Analyse de sécurité des images candidates

| Image | Image ID | CRITICAL | HIGH | MEDIUM | LOW | SBOM (composants) | Intégrité `verify_scan.py` |
|---|---|---|---|---|---|---|---|
| `stokora-spark:rd2-sec01-d2` | `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7` | 0 | **0** | 5 | 0 | 573 | PASS 44/44 |
| `stokora-api:rd2-sec01-d2` | `sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6` | 0 | **0** | 5 | 0 | 552 | PASS 44/44 |
| `stokora-spark:rd2-sec01-d1` (défaut ressources) | `sha256:613fb7ca707a…` | 0 | 0 | 5 | 0 | — | PASS — **écarté** (§8.1) |

Disparues par rapport à c1 : CVE-2024-6763, CVE-2025-11143, CVE-2025-68161, CVE-2026-1002, **CVE-2026-10050**, **CVE-2026-2332**, CVE-2026-34477 à -34481, CVE-2026-6790. Nouvelles par rapport à c1 : **aucune**. Aucun `.trivyignore`, aucune exception.

MEDIUM restants (hors politique de gate 0C/0H, dette documentée) :

| CVE | Composant | Installé | Corrigé | Emplacement |
|---|---|---|---|---|
| CVE-2025-48924 | commons-lang | 2.6 | — | `commons-lang-2.6.jar` |
| CVE-2026-6860 | vertx-core | 4.5.26 | 4.5.27 / 5.0.12 | `vertx-core-4.5.26.jar` |
| CVE-2026-45205 | commons-configuration2 | 2.10.1 | 2.15.0 | shadé dans `hadoop-client-runtime-3.5.0.jar` |
| CVE-2026-57914 | kerby-asn1 | 2.0.3 | 2.1.2 | shadé dans `hadoop-client-runtime-3.5.0.jar` |
| CVE-2026-49844 | log4j-api | 2.25.4 | 2.25.5 / 2.26.1 | `log4j-api-2.25.4.jar` |

## 8. Bugs trouvés et correctifs

### 8.1 Ressources Jetty perdues (défaut de l'outil, candidat d1)

La sonde d1 a renvoyé `Jetty.VERSION = "12.1.z-SNAPSHOT"` : `apply` ne recopiait pas les ressources non-classes des packages relocalisés (`http/encoding.properties`, `http/mime.properties`, `http/useragents`, `server/favicon.ico`, `server/jetty-dir.css`, `version/build.properties`). Correctif : relocalisation des ressources avec leur package, contrôle octet pour octet dans `reproduce`, test de non-régression. d2 : `jetty_version = "12.1.16"`. Le plan 4.0.5 historique est inchangé (network-common/parquet : `resources=0`).

### 8.2 Delta 4.4 refuse le voyage temporel au-delà de 7 jours (régression fonctionnelle)

`tests/ml/test_leakage.py` a échoué sur d2 (tentative 1 conservée : `EV/tests/d2_attempt1_FAILED_delta44_time_travel_retention_leakage_benchmark_asof.log`) avec `DELTA_UNSUPPORTED_TIME_TRAVEL_BEYOND_DELETED_FILE_RETENTION_DURATION` en lisant la version 0 de la table Gold figée du STEP 07 (commits du 2026-11-17, ≈ 23 jours). Le contrôle `spark.databricks.delta.vacuum.enforceTimeTravelWithinDeletedFileRetentionDuration` existe dans Delta 4.4.1 et pas dans 4.0.1 (recherche dans les deux JAR). La table vérifiée en lecture seule porte `delta.appendOnly=true` et ne contient **aucune** action `remove` : les versions épinglées restent intégralement adossées à leurs fichiers. Correctif minimal dans `pipelines/storage/bronze.py` (session partagée) : désactivation de ce contrôle, avec justification en commentaire ; un fichier réellement manquant ferait toujours échouer la lecture. Le paramètre est ignoré par Delta 4.0.1 (c1 rejoué : résultats identiques). Après correctif : fuite 8/8, as-of 8/8, benchmark identique (§8.3). Dette : le contrat de reproductibilité dépend aussi de `delta.logRetentionDuration` (30 jours par défaut) ; recommandation : déclarer des durées de rétention longues sur les tables d'ancrage (modification de table : décision du propriétaire).

### 8.3 Écarts JAR hôte / image (reproductibilité)

Comparaison entrée par entrée des 4 JAR re-shadés (hôte Windows CPython 3.14.6 + zlib-ng 2.2.4 contre image) : noms, ordre, CRC32, tailles décompressées, horodatages, attributs **identiques** ; `create_system` différent sur **100 %** des entrées (0 contre 3) et tailles compressées différentes sur 93 à 97 % des entrées dégonflées (5 503/5 696, 2 060/2 137, 1 052/1 126, 15 892/17 016). Preuve de l'implémentation deflate : les mêmes entrées recompressées donnent des flux différents sous zlib-ng (hôte) et zlib 1.2.11 (environnement de build) (`EV/reproducibility/deflate_implementation_probe.txt`). Après fixation de `create_system`, seul le flux compressé diffère sur l'hôte ; l'outil corrigé exécuté dans `spark:4.2.1-python3` redonne les 4 JAR de l'image **octet pour octet** (`EV/reproducibility/sha256_matrix.txt`).

| Niveau d'équivalence | Hôte ↔ image | Build ↔ image |
|---|---|---|
| Octet pour octet | non (deflate) | **oui** (4/4) |
| Sémantique (contenu décompressé, métadonnées) | **oui** (après correctif `create_system`) | oui |
| Fonctionnelle | — | **oui** (sonde + régression §9) |

## 9. Régression synthétique sur digests exacts

Conteneurs : `--network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 1024`, mémoire bornée, source montée en lecture seule, volume du propriétaire `stokora-step06-baseline_derived` monté **en lecture seule**, sorties du benchmark en `tmpfs`.

| Suite | Image | Résultat | Preuve |
|---|---|---|---|
| Hôte : contrats données réelles + adaptateur FRN + épinglage/outil | CPython 3.14 | 58/58 OK (45 historiques + 13 nouveaux) | `EV/tests/host_unittest.log` |
| API : `test_dataset_route` + `test_contracts` | api-d2 | 30/30 OK | `EV/tests/d2_api_realdata.log` |
| FRN Spark : cycle de vie + fixture | spark-d2 | 11/11 OK | `EV/tests/d2_spark_frn.log` |
| Données : adaptateur FRN (dont `test_real_data_runtime_gate_is_closed`) + contrats métier + épinglage | spark-d2 | 33/33 OK | `EV/tests/d2_data_unittest.log` |
| DATA-01 Bronze | spark-d2 | PASS (idempotence, isolation tenant, falsification fail-closed, 3/3 quarantaines) | `EV/tests/d2_tests.integration.lambda.test_data01_bronze_ingestion.log` |
| BUSINESS-01 | spark-d2 | PASS (oracles A01/A02, isolation, quarantaine FK, barrière atomique, équivalence incrémentale) | `…test_business01_marts.log` |
| SCALE-01 | spark-d2 | PASS (SIM_A=40 800, SIM_B=7 200, idempotent) | `…test_scale01_distributed.log` |
| Fuite (leakage) | spark-d2 | 8/8 PASS (après §8.2) | `EV/tests/d2_leakage_benchmark_asof.log` |
| As-of / pré-STEP 08 | spark-d2 | 8/8 PASS | idem |
| Benchmark STEP 07 figé | spark-d2 et c1 | `run_id ce12a62d…`, 783 lignes, somme de contrôle `-120892596235990129429`, métriques identiques octet pour octet (SHA-256 `aa4f665a…` des deux côtés) | `EV/tests/{d2,c1}_leakage_benchmark_asof.log` |
| STEP 08 E2E | spark-d2 | 10/10 PASS (`STEP08_SUMMARY`), valeurs identiques à l'acceptation STEP 08 (§9.1) | `EV/tests/d2_step08_e2e.log` |
| Matérialisation STEP 09 | spark-d2 | PASS (`MATERIALIZED business_gold`, `MATERIALIZE_DONE`), modèle GBT relu depuis MLflow (`run_id b80d75ec…`, inférence prospective 560 jours / 80 semaines) | `EV/tests/d2_step09_materialize.log` |
| STEP 09AB (prévision + solveur, section Spark incluse) | spark-d2 | 9/9 PASS (tentative 2 ; tentative 1 : erreur de harnais, répertoire monté en lecture seule alors que le test y écrit son résumé — conservée) | `EV/tests/d2_step09ab.log` |
| DECISION-01 solveur | spark-d2 | 24/24 PASS (`DECISION01_SUMMARY`) | `EV/tests/d2_decision01_solver.log` |
| Delta / Structured Streaming 4.0.5 → 4.2.1 → 4.0.5 | c1, d2, c1 | PASS (§9.2) | `EV/tests/delta_streaming_compat.log` |
| Connecteur Kafka | spark-d2 | PASS : SASL/PLAIN, identité broker via API Admin, écriture batch, lecture `availableNow` (1 000 + 500 puis 250 nouveaux offsets), 1 750 lignes / 1 750 clés distinctes, kafka-clients 3.9.2 (tentative 1 : broker non démarré, `KAFKA_OPTS` exigé par l'image — conservée) | `EV/tests/d2_kafka_connector_probe.log` |
| Navigateur (catalogue serveur, accessibilité, responsive) | api-d2 + web-c2 | 33/33 PASS ; seules les sources synthétiques sélectionnables, M5 absent, FreshRetailNet-LT affiché « ventes normalisées, montants indisponibles » | `EV/ui/` |

Jeux DATA-01 : régénérés par la procédure reproductible existante (graine 42) ; les 18 fichiers sont **identiques** (SHA-256) aux originaux de `docs/evidence/data-01/datasets` (`EV/data01-regen/regen_vs_original.txt`).

### 9.0 Sonde d'isolation d'exécution (d2)

`--network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 1002:1002 --memory 4g --pids-limit 512` : rc=0 en 39 862 ms ; uid 1002 ; Delta 3 versions, 637 lignes, MAE GBT rechargé 0,027624, 4 coefficients LR (identiques à c1) ; pied de page Parquet JSON via la JVM OK ; `jetty_version = 12.1.16`, `spark_version = 4.2.1` ; 5 sockets en écoute, tous sur `127.0.0.1` ; classes chargées : `org.sparkproject.jetty` 161, Jackson shadé Parquet 375, Guava shadé 184, Jetty shadé Hadoop 0, JLine 0 ; aucune classe connecteur/`HttpParser`/`QueuedThreadPool`/Digest chargée (`EV/probe/d2_run.txt`, `d2_class_counts.txt`). Pile UI isolée (§9) : API sur réseau Docker `--internal` sans port publié (écoute `0.0.0.0:8000` dans ce réseau, autres sockets en boucle locale), web publié sur `127.0.0.1:3013` uniquement, requête sans session redirigée (307). Les restrictions réseau restent une défense en profondeur, pas la remédiation.

### 9.1 STEP 08 / STEP 09 comparés à l'acceptation STEP 08

| Contrôle | Acceptation STEP 08 (`stokora-spark:step08-s1`, Spark 4.0.5) | d2 (Spark 4.2.1) |
|---|---|---|
| Split chronologique | train 168 000 / val 201 600 / test 201 040 | identique |
| Fuite par perturbation future | `historical_diffs=0` | `historical_diffs=0` |
| P01 sélectionné | `mllib_gbt_regressor`, val MAE 3,030357, `reload_diff=0.0` | identique |
| P02 | `p02_rf_regressor`, 320 prédictions, MAE 1,33562, F1 0,777143 | identique |
| Publication atomique | 197 984 j / 25 824 7 j / 320 / 3 | identique (`attempt=7eeedfc9`) |
| Isolation tenant | SIM_A 12 951 / SIM_B 12 873 | identique |
| Compatibilité D01 | 20 entrées, OPTIMAL, 6 623,70 / 80 724,81 MAD, 160 u | identique |
| STEP 09AB | 6/6 (section Spark ignorée faute de jeux matérialisés) | **9/9** : réconciliation 25 824 groupes 7 j complets, 0 doublon, 0 rupture de continuité ; inférence 2025-12-24 ; budget D01 contraignant 19 132,94 (dépensé 19 086,65) |

Les identifiants d'expériences/runs MLflow diffèrent (nouvelle exécution), les métriques et comptages sont identiques.

### 9.2 Compatibilité du journal Delta et des checkpoints

Données synthétiques (`is_simulated=true`, unité `each`). c1 (Spark 4.0.5 / Delta 4.0.1) écrit 12 commits (checkpoint Parquet à la version 10) et un flux fichier → Delta avec checkpoint ; d2 (Spark 4.2.1 / Delta 4.4.1) lit la table (120 lignes, voyage temporel v0 = 10 lignes), ajoute la version 12, **reprend le flux depuis le checkpoint 4.0.5** avec un nouveau fichier (8 lignes, 8 identifiants distincts : exactement une fois) ; c1 relit ensuite la table écrite par d2 (130 lignes). Protocole inchangé (lecteur 1 / écrivain 2, fonctionnalités `appendOnly`, `invariants`) : aucune montée de protocole silencieuse, retour arrière possible.

## 10. Gate données réelles : verdict

`require_real_data_runtime_clearance()` (`pipelines/adapters/freshretailnet.py`) lève inconditionnellement `SECURITY_BLOCKED` ; son docstring précise que la levée est « une décision de sécurité du propriétaire inscrite au registre, jamais une décision d'agent ni de variable d'environnement ». Le critère technique bloquant du registre (HIGH résiduels) est désormais satisfait par d2, mais :

1. la décision du propriétaire levant le gate n'existe pas dans le registre ;
2. d2 est un candidat isolé, non adopté dans la pile (`infra/compose/stokora.yml` non modifié par cette mission).

Verdict : **BLOCKED**. Le gate n'a été ni modifié ni contourné ; le registre (`PRE_STEP_08_ISSUE_REGISTER.md`, RD2-SEC-01) est mis à jour avec l'état d2. Conséquence : les étapes 10 à 13 de la mission (Bronze/Silver/Gold réels 500 → 1 000 → complet, MLlib/MLflow réels, rejouage CDC historique réel, sélection FreshRetailNet-LT dans l'interface) sont **BLOCKED** ; l'interface continue d'afficher la source comme bloquée par le serveur (aucun marquage manuel).

## 11. Performance (protocole et mesures)

Protocole : benchmark STEP 07 figé (`pipelines.ml.run_baselines`), mêmes entrées (volume du propriétaire en lecture seule), conteneurs `--cpus 2 --memory 4g`, exécutions **entrelacées** c1/d2, 3 tours, même hôte (16 Go, Docker Desktop 7,6 Gio, autres conteneurs du propriétaire actifs). Mesures produites par le programme (cgroup `memory.peak`, chronomètres internes) et durée conteneur côté hôte. Aucun objectif chiffré n'est fixé (Performance Standard V1.0 : budgets soumis au propriétaire). Données : `EV/perf/run_baselines_ab.jsonl`, `EV/perf/summary.json`.

| Mesure (médiane, n = 3) | c1 Spark 4.0.5 | d2 Spark 4.2.1 | Écart | Plages |
|---|---|---|---|---|
| Durée conteneur | 20 993 ms | 22 111 ms | +5,3 % | 20 972–21 246 / 21 598–22 484 |
| Démarrage à froid | 13,032 s | 13,977 s | +7,3 % | 12,875–13,073 / 13,834–14,226 |
| Exécution à chaud | 2,223 s | 2,033 s | −8,5 % | 2,147–2,371 / 1,973–2,174 (chevauchement) |
| Total programme | 18,661 s | 19,924 s | +6,8 % | 18,627–18,921 / 19,399–20,167 |
| Pic mémoire cgroup | 1 072 Mio | 1 159 Mio | +8,1 % | sans chevauchement |

Lecture : d2 démarre environ 1 s plus lentement et consomme environ 90 Mio de plus au pic ; l'écart à chaud n'est pas concluant (plages qui se chevauchent, n = 3). Le pic reste à 28 % de la limite de 4 Gio, compatible avec l'hôte 16 Go. Sonde d'exécution d2 : 39 862 ms. STEP 08 E2E d2 : 196,3 s contre 170,1 s à l'acceptation — **non comparable** (n = 1 de chaque côté, et la sonde Delta tournait en parallèle) ; aucun pic mémoire STEP 08 n'a été mesuré sur d2.

## 12. Organisation des dépôts et stratégie de réconciliation

- Un seul `.git` commun (`${USERPROFILE}\Documents\STOKORA\.git`) ; worktrees : `STOKORA` (`main`, `a304005`), `STOKORA-sec01-cycle01` (`opus/ui-redesign`, `9d173ad`) et 3 worktrees obsolètes (« prunable »).
- `main` (racine `f4c554d`, 3 commits) et `opus/ui-redesign` (racine `2093fbf`, 31 commits) n'ont **aucun ancêtre commun** ; `origin/main` (`7fd0c11`) **est** un ancêtre de `opus/ui-redesign` (25 commits d'avance). Le `main` local est donc une histoire ancienne disjointe de la lignée publiée.
- 117 chemins n'existent que dans `main` (surtout `docs/evidence`, prompts de sprint, rapports), 342 que dans `opus/ui-redesign`.
- Stratégie proposée (non exécutée) : poursuivre sur `opus/ui-redesign` ; **aucune fusion d'histoires non liées** ; reprendre sélectivement, par copie revue, les documents utiles de `main` ; garder `docs/evidence` hors Git ; supprimer les worktrees obsolètes seulement sur décision du propriétaire. Les entrées UI V2/V3 non commitées du propriétaire n'ont pas été touchées ni commitées.

## 13. Fichiers modifiés et raisons

| Fichier | Raison |
|---|---|
| `infra/docker/jar-remediation/jarpatch.py` | durcissements §6, correctifs §8.1 et §8.3 |
| `infra/docker/jar-remediation/plan-spark-4.2.1.json` | plan de re-shading Spark 4.2.1 (6 copies, 15 lacunes justifiées) |
| `infra/docker/jar-remediation/spark42-artifacts.tsv`, `spark42-upstream-urls.json` | épinglage SHA-256 + URL Maven Central |
| `infra/docker/jar-remediation/gen_spark42_dockerfile.py`, `infra/docker/spark42.Dockerfile` | Dockerfile généré, vérifiable (`--check`) |
| `infra/docker/jar-remediation/runtime_probe.py` | sonde : JAR Delta par variable, pied de page Parquet via JVM, versions Jetty/Spark |
| `pipelines/storage/bronze.py` | JAR Delta configurables (`STOKORA_DELTA_JARS`) ; correctif §8.2 |
| `pipelines/streaming/consume_cdc.py` | JAR Kafka configurables (`STOKORA_KAFKA_JARS`) |
| `tests/security/test_spark42_pins.py` | 13 tests d'épinglage et de règles de l'outil |
| `docs/security/RD2_SEC_01_JAR_REMEDIATION.md`, `docs/diagrams/rd2_sec01_final_remediation.mmd`, `reports/audits/PRE_STEP_08_ISSUE_REGISTER.md`, ce rapport | documentation |

Les valeurs par défaut historiques (Delta 4.0.1, Kafka 4.0.0) sont conservées : la pile déployée et l'image c1 ne changent pas de comportement.

## 14. Commits Git

Commits locaux Conventional Commits, **non poussés** (aucun push, aucune fusion, aucune réécriture d'historique) ; seuls les fichiers de la mission sont indexés, jamais les entrées UI V2/V3 du propriétaire (`infra/compose/stokora.yml`, `scripts/ui/*`, `services/web/**`, `UI_REDESIGN_V2_ACCEPTANCE.md`).

| Commit | Contenu | Contrôles avant commit |
|---|---|---|
| `1e41114` `fix(security): move the Spark runtime to 4.2.1 with verified Jetty 12.1 re-shading (RD2-SEC-01)` | runtime, outil, plan, épinglage, sessions Spark, tests (10 fichiers) | `gen_spark42_dockerfile.py . --check` rc=0 ; `py_compile` OK ; 13/13 tests ; Gitleaks v8.30.1 sur le diff indexé : 0 fuite |
| commit suivant `docs(security): …` | ce rapport, `RD2_SEC_01_JAR_REMEDIATION.md`, diagramme, registre | Gitleaks : 0 fuite |

Note de traçabilité : la fixation de `create_system` dans `jarpatch.py` est postérieure au build de d2. La version commitée de l'outil, exécutée dans l'environnement de build (`spark:4.2.1-python3`), redonne les 4 JAR de l'image d2 octet pour octet : un rebuild depuis ce commit produit les mêmes JAR.

## 15. Questions / réponses

1. **Pourquoi Spark 4.2.1 et pas un correctif Jetty 11 ?** Aucun Jetty 11 corrigé n'est public (11.0.26 maximum, correctifs en 11.0.29/11.0.31). Spark 4.2.x embarque Jetty 12.1.8 : le correctif public 12.1.16 est un correctif **de même ligne**, compatible binaire au sens de la ligne 12.1, et non une substitution de version majeure.
2. **Le re-shading de Jetty 12.1.16 dans spark-core est-il sûr ?** `reproduce` prouve que la copie de Spark est exactement Jetty 12.1.8 relocalisé (1 843 classes, 0 différence de pool de constantes, 6 ressources identiques) ; `verify` prouve la liaison (classes, membres, noms réflexifs, fournisseurs ServiceLoader, nouvelles références externes = 0) ; la sonde charge 161 classes Jetty sans erreur et lit `Jetty.VERSION = 12.1.16`.
3. **Pourquoi Delta 4.4.1 ?** C'est la version publiée pour la ligne Spark 4.2 (`delta-spark_4.2_2.13`) ; aucune version Delta ne cible Spark 4.3. La compatibilité du journal et des checkpoints existants est démontrée dans les deux sens (§9.2).
4. **Le correctif Delta §8.2 affaiblit-il la sécurité ?** Non : c'est un garde-fou de rétention de données, pas un contrôle d'accès. Les tables STOKORA sont en ajout seul, sans `VACUUM`, et la table figée vérifiée ne contient aucun `remove` ; un fichier manquant fait toujours échouer la lecture.
5. **Pourquoi le gate n'est-il pas levé alors que le scan est à 0 HIGH ?** Le mécanisme établi réserve la levée au propriétaire, inscrite au registre ; un agent ne peut pas la prendre, même quand le critère technique est atteint.
6. **Les MEDIUM restants bloquent-ils ?** Non selon la politique (0C/0H) ; ils sont listés comme dette (§7) et ne sont ni supprimés ni ignorés.
7. **Les JAR sont-ils reproductibles ?** Oui en environnement de build (octet pour octet) ; entre hôte Windows et image, seuls les flux deflate diffèrent (implémentation zlib), le contenu étant sémantiquement identique (§8.3).

## 16. Limitations et dettes

- Identités PGP non ancrées hors Spark (§5).
- Contrat de reproductibilité des versions épinglées Delta dépendant de la rétention du journal (§8.2).
- 5 MEDIUM (§7).
- Connecteur Kafka vérifié contre un broker éphémère, pas la chaîne complète PostgreSQL → Debezium → Kafka (qui reste couverte par les certifications STEP 05 sur la pile existante, non rejouées ici sur d2).
- Mesures de performance à faible effectif (n = 3) ; STEP 08 non re-mesuré en conditions isolées.
- Deux correspondances Gitleaks dans les preuves hors Git (`EV/d1-upstream/*.vuln.json`) : variable `GPG_KEY` de l'image officielle Spark = empreinte publique de 40 caractères hexadécimaux de la clé de signature des versions, pas un secret.

## 17. État final et prochain gate

| Élément | État |
|---|---|
| Objectif sécurité Option D (0 CRITICAL / 0 HIGH sans exception) | **atteint** par `rd2-sec01-d2` (Spark et API) |
| Régression synthétique sur digests exacts | PASS (2 tentatives en échec conservées : correctif Delta 4.4 réel ; deux erreurs de harnais) |
| Pile déployée | **inchangée** (aucun candidat déployé, `infra/compose/stokora.yml` non modifié par la mission) |
| Gate `require_real_data_runtime_clearance()` | **fermé**, non modifié |
| Données réelles | aucune ligne FreshRetailNet-LT traitée par Spark, MLlib, MLflow ou Kafka |
| Verdict global | **PARTIAL** |

Prochain gate (décision du propriétaire, à inscrire au registre RD2-SEC-01 avec sa date) :

1. adopter `stokora-spark:rd2-sec01-d2` et `stokora-api:rd2-sec01-d2` comme runtime (mise à jour de la pile, puis cold start et redémarrage) ;
2. lever `require_real_data_runtime_clearance()` pour ce runtime.

Ensuite seulement : Bronze réel 500 séries → 1 000 → complet (split d'évaluation verrouillé de 70 000 lignes préservé), Silver (cycle de vie, hiérarchie catégorie 161), Gold sans double comptage, baselines + MLlib + MLflow (split final non déverrouillé), rejouage CDC historique, sélection serveur de FreshRetailNet-LT dans l'interface. Aucune de ces étapes n'est engagée par un agent sans cette décision.
