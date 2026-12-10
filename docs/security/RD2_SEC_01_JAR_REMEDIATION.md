# RD2-SEC-01 — Remédiation des bibliothèques embarquées du runtime Spark/API

Statut : **2026-12-10 (Option D) — candidat `rd2-sec01-d2` (Spark 4.2.1 + Delta 4.4.1 + Jetty 12.1.16 re-shadé) : 0 CRITICAL / 0 HIGH, régression synthétique PASS ; gate données réelles toujours FERMÉ** (la levée reste une décision du propriétaire inscrite au registre). Les sections 1 à 6 décrivent le candidat intermédiaire `rd2-sec01-c1` (Spark 4.0.5, 2 HIGH) ; la section 8 décrit le candidat retenu.
Diagrammes : [`rd2_sec01_jar_remediation.mmd`](../diagrams/rd2_sec01_jar_remediation.mmd) (c1, Spark 4.0.5) · [`rd2_sec01_final_remediation.mmd`](../diagrams/rd2_sec01_final_remediation.mmd) (d2, Spark 4.2.1).
Rapport final : [`reports/audits/RD2_SEC_01_FINAL_REMEDIATION.md`](../../reports/audits/RD2_SEC_01_FINAL_REMEDIATION.md).
Preuves (hors Git, convention du projet) : `STOKORA/docs/evidence/real-data-implementation/security/`.

## 1. Constat de départ (base Trivy figée du 2026-12-10)

| Image | Image ID | CRITICAL | HIGH (occurrences) | CVE distinctes C/H |
|---|---|---|---|---|
| `stokora-api:ui-redesign-s1` | `sha256:e8c75632…` | 0 | 24 | 16 |
| `stokora-spark:step09-s1` | `sha256:c8f32184…` | 0 | 24 | 16 |

Toutes les occurrences se trouvent dans trois jars « shadés » (copies relocalisées de bibliothèques tierces) de Spark 4.0.5 :

| Jar porteur | Copie embarquée | Version | CVE HIGH |
|---|---|---|---|
| `spark-network-common_2.13-4.0.5.jar` | Guava (`org.sparkproject.guava`) | 33.4.0 | CVE-2026-102554 |
| `parquet-jackson-1.15.2.jar` | Jackson core/databind (`shaded.parquet…`) | 2.18.1 | CVE-2026-68494, -89407, -89425, -54512, -54513, -68497, -91776, -91777 |
| `hadoop-client-runtime-3.4.3.jar` | Guava ×2, Jackson 2.12.7, JLine 3.9.0, Jetty 9.4.57 | divers | Guava, Jackson (dont CVE-2025-52999), JLine (CVE-2026-56740/56741/77422/77423), Jetty (CVE-2026-2332) |
| `spark-core_2.13-4.0.5.jar` | Jetty 11.0.24 (`org.sparkproject.jetty`) | 11.0.24 | CVE-2026-2332 (jetty-http), CVE-2026-10050 (jetty-security) |

## 2. Alternatives amont vérifiées (Maven Central)

| Option | Résultat |
|---|---|
| Spark 4.0.x plus récent | 4.0.5 est la dernière 4.0.x. |
| Spark 4.2.1 / 4.3.0 | Jetty 12.1.8 (correctif 12.1.10) et Guava 33.6.0 (correctif 33.7.2) : non propre, et migration majeure. |
| Hadoop 3.5.0 | Jackson 2.18.6, Jetty 9.4.58, JLine 3.9.0 : non propre. |
| Jetty 11 / 9.4 corrigé public | Jetty 11 public plafonne à 11.0.26 (correctifs 11.0.29/11.0.31), 9.4 à 9.4.58 (correctifs 9.4.60/9.4.63) : **aucune version corrigée publique**. |
| Guava 33.7.2, Jackson 2.18.12 | Disponibles → utilisés. |

## 3. Méthode : re-shading vérifié (`infra/docker/jar-remediation/`)

1. **reproduce** — preuve que chaque copie embarquée est exactement « upstream d'origine + relocation » : mêmes classes, signatures équivalentes (références de classes, champs, méthodes), fichiers de service identiques. Les 5 copies passent (2020 / 1073 / 2016 / 1969 / 936 classes). Constat : la copie Guava « hadoop-shaded » déclare 33.4.8 dans ses métadonnées mais correspond exactement à Guava 32.0.1-jre.
2. **apply** — retrait des préfixes vulnérables, ajout de l'upstream corrigé relocalisé avec les mêmes règles (Guava 33.7.2 + failureaccess 1.0.3, Jackson 2.18.12), retrait de JLine et de Jetty de `hadoop-client-runtime` (uniquement utilisés par la console/serveurs HTTP des démons Hadoop). Sortie déterministe (horodatage fixe), provenance écrite dans `META-INF/STOKORA-REMEDIATION.txt` et `/opt/spark/STOKORA-jar-remediation.json`.
3. **verify** — fail-closed dans le build : toutes les références classe/membre vers les préfixes gérés sont résolues sur `/opt/spark/jars`, `/opt/bronze-jars`, `/opt/kafka-jars`. Résultat image : `classes=122609 referencing_classes_with_gaps=13 justified=13 unjustified=0`. Les 13 classes justifiées (YARN shell WebSocket, `HttpServer2` et servlets des démons Hadoop, helper XSD de Spark) ne sont pas utilisées par STOKORA (Spark `local[*]`, pas de démon Hadoop).

Les 22 artefacts amont sont téléchargés par `ADD --checksum=sha256:…` (empreintes vérifiées contre les SHA-1 Maven Central).

## 4. Résultats sur les candidats (`rd2-sec01-c1`)

| Image | Image ID | CRITICAL | HIGH | MEDIUM | LOW | Nouvelles vulnérabilités vs base |
|---|---|---|---|---|---|---|
| `stokora-spark:rd2-sec01-c1` | `sha256:beb98243…` | 0 | **2** | 15 | 1 | 0 |
| `stokora-api:rd2-sec01-c1` | `sha256:14be02c8…` | 0 | **2** | 15 | 1 | 0 |

HIGH résiduels (les deux images) : CVE-2026-2332 (`jetty-http` 11.0.24) et CVE-2026-10050 (`jetty-security` 11.0.24), dans `spark-core_2.13-4.0.5.jar`.

Régression synthétique sur les candidats (`--network none --read-only --cap-drop ALL --security-opt no-new-privileges`) : voir le rapport `reports/audits/REAL_DATA_IMPLEMENTATION_CONTINUATION.md` (sonde d'exécution identique à la base, tests FRN Spark 11/11, API 30/30, suites synthétiques).

## 5. Pourquoi Jetty 11 de spark-core ne peut pas être retiré

`SparkContext` appelle inconditionnellement `MetricsSystem.getServletHandlers()` (`ldc ServletContextHandler`, vérifié par `javap`) : 77 classes `org.sparkproject.jetty` sont chargées même avec `spark.ui.enabled=false`. La sonde montre en revanche qu'**aucune** classe permettant d'écouter (`ServerConnector`, `HttpConnection`, `HttpParser`, `QueuedThreadPool`, authentification Digest) n'est chargée, et que les seuls sockets en écoute sont sur `127.0.0.1` (passerelle Py4J et RPC/BlockManager du driver). Les deux CVE (contrebande de requêtes HTTP, contournement Digest) exigent un connecteur HTTP actif : elles sont **présentes mais non atteignables** dans la configuration STOKORA. Ce n'est pas une suppression du constat : le scanner continue de les rapporter et le gate les compte.

## 6. Décision requise du propriétaire (RD2-SEC-01)

`require_real_data_runtime_clearance()` reste fermé. Options documentées :

| Option | Effet | Risque résiduel |
|---|---|---|
| A. Accepter formellement le risque résiduel des 2 CVE Jetty, conditionné à : UI Spark désactivée, aucun port publié, `--network` interne, sonde « aucun connecteur Jetty » dans la CI | Débloque Bronze/Silver/Gold réels, MLlib, rejouage CDC | 2 HIGH présents mais non atteignables ; à réévaluer à chaque nouvelle base |
| B. Attendre une version Spark embarquant Jetty ≥ 12.1.10 (ou 11.0.31) | Aucun traitement réel d'ici là | Aucun |
| C. Support commercial Jetty 11 (binaire corrigé) re-shadé avec la même méthode | Débloque après qualification | Dépendance fournisseur |

Aucune de ces options n'est prise par un agent : la décision et sa date doivent être inscrites dans `reports/audits/PRE_STEP_08_ISSUE_REGISTER.md`.

## 7. Questions / réponses

1. **Le re-shading modifie-t-il le comportement de Spark ?** Non mesurable sur la sonde : mêmes sorties (Delta 3 versions, 637 lignes, MAE GBT rechargé 0,027624, 4 coefficients LR) et mêmes volumes de classes chargées par espace de noms (± quelques classes Guava liées à la nouvelle version).
2. **Pourquoi ne pas simplement supprimer les jars vulnérables ?** Ils sont requis (réseau Spark, métadonnées Parquet, client Hadoop) ; seules les copies embarquées sont remplacées.
3. **Comment éviter une relocation incomplète ?** L'étape `reproduce` refuse le build si l'upstream d'origine relocalisé ne redonne pas exactement la copie embarquée ; `verify` refuse toute référence non résolue non justifiée.
4. **Les jars produits sont-ils reproductibles ?** Correction du 2026-12-10 : l'attribution antérieure des écarts hôte/image à la seule compression était incomplète. La comparaison entrée par entrée (`EV-final/reproducibility/entry_level_comparison.jsonl`) montre deux causes : (a) `create_system` (0 sous Windows, 3 sous Linux, posé par `zipfile`) différait sur **toutes** les entrées ; (b) les flux deflate diffèrent (zlib-ng 2.2.4 sur l'hôte, zlib 1.2.11 dans l'image de build ; preuve `deflate_implementation_probe.txt`). Noms, ordre, CRC32, tailles décompressées, horodatages et attributs sont identiques. `jarpatch.py` fixe désormais `create_system=3` ; la même version de l'outil, exécutée dans l'environnement de build, redonne les 4 JAR de l'image **octet pour octet** (`sha256_matrix.txt`).
5. **Le gate peut-il être levé par variable d'environnement ?** Non : le docstring de `require_real_data_runtime_clearance()` l'interdit et un test (`test_real_data_runtime_gate_is_closed`) le vérifie.

## 8. Option D retenue : Spark 4.2.1 + Delta 4.4.1 + correctif Jetty de même ligne (`rd2-sec01-d2`)

Les deux HIGH résiduels de c1 (Jetty 11.0.24) n'ont pas de correctif public en 11.x. Spark 4.2.x embarque Jetty **12.1.8**, ligne pour laquelle les correctifs publics existent (CVE-2026-2332 corrigée en 12.1.7, CVE-2026-10050 en 12.1.10). Le candidat retenu combine :

| Élément | Avant (c1) | Après (d2) | Origine |
|---|---|---|---|
| Spark / Scala / Java | 4.0.5 / 2.13 / OpenJDK 21 (UBI) | **4.2.1** / 2.13 / OpenJDK 21 (UBI) | image officielle `spark:4.2.1-python3` épinglée par digest, `spark-core` identique à Maven Central, signature PGP vérifiée (KEYS Apache) |
| Delta Lake | 4.0.1 | **4.4.1** (`delta-spark_4.2_2.13`) | Maven Central, compilé contre Spark 4.2.0 |
| Jetty embarqué (`org.sparkproject.jetty`) | 11.0.24 | **12.1.16** (même ligne 12.1, 14 modules) | re-shading vérifié, `plan-spark-4.2.1.json` |
| Guava (network-common, hadoop) | 33.7.2 | 33.7.2 | re-shading vérifié |
| Jackson (parquet, hadoop) | 2.18.12 | 2.21.9 (parquet) / 2.18.12 (hadoop) | re-shading vérifié |
| Netty, Jackson directs, Snappy, LZ4 | — | 4.2.22, 2.21.9, 1.1.10.12, 1.11.4 | remplacement de JAR directs |
| Connecteur Kafka | 4.0.0 | 4.2.1 + kafka-clients 3.9.2 | `STOKORA_KAFKA_JARS` |

Outil durci (`jarpatch.py`) : ressources de package relocalisées avec leur package (défaut réel détecté sur d1 : `mime.properties`, `build.properties`… perdus, `Jetty.VERSION = 12.1.z-SNAPSHOT`), comparaison octet à octet des ressources dans `reproduce`, contrôle des noms de classes réflexifs, des fournisseurs ServiceLoader et des nouvelles références externes, inventaire différentiel des lacunes de liaison héritées de Spark amont (`--emit` / `--baseline`), métadonnées ZIP indépendantes de la plateforme. Vérification image : `classes=119780`, 15 lacunes justifiées, 0 non justifiée, 25 héritées de l'amont.

| Image | Image ID | CRITICAL | HIGH | MEDIUM | LOW | Intégrité scan |
|---|---|---|---|---|---|---|
| `stokora-spark:rd2-sec01-d2` | `sha256:2b9e13ad…` | 0 | **0** | 5 | 0 | PASS 44/44 |
| `stokora-api:rd2-sec01-d2` | `sha256:35a7faf4…` | 0 | **0** | 5 | 0 | PASS 44/44 |

Aucun `.trivyignore`, aucune suppression. Résultats de régression, compatibilité Delta/checkpoints, Kafka, navigateur et performance : rapport final. Le gate `require_real_data_runtime_clearance()` n'est **pas** modifié : sa levée reste une décision du propriétaire.
