# RD2-SEC-01 — Remédiation des bibliothèques embarquées du runtime Spark/API

Statut : **remédiation implémentée et validée sur données synthétiques ; gate données réelles toujours BLOQUÉ** (2 HIGH résiduels, décision propriétaire requise).
Diagramme : [`docs/diagrams/rd2_sec01_jar_remediation.mmd`](../diagrams/rd2_sec01_jar_remediation.mmd).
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
4. **Les jars produits sont-ils reproductibles ?** Le contenu (noms, ordre, octets décompressés, horodatages) est identique entre l'hôte et l'image ; seuls les octets compressés diffèrent selon l'implémentation zlib (`jar_host_vs_image_comparison.json`).
5. **Le gate peut-il être levé par variable d'environnement ?** Non : le docstring de `require_real_data_runtime_clearance()` l'interdit et un test (`test_real_data_runtime_gate_is_closed`) le vérifie.
